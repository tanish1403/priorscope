"""Read research material from files: papers, drafts, slides, spreadsheets, code and notebooks.

Everything here is deterministic code (no model), so it works the same with any model or none.
It splits what it reads into two parts:

* idea text: what the work is about (abstract, introduction, method; docstrings, comments and
  markdown of code), used for the idea and its claims;
* data text: what the work measured (results and experiment sections, tables, notebook outputs),
  used for "Your results".

Office files (.docx, .pptx, .xlsx) are zip archives of XML, read with the standard library and
defusedxml, so no extra dependency is needed. Archive members are size-capped (zip bombs), and
nothing in a file is ever executed: code is parsed with `ast`, never imported or run.
"""
from __future__ import annotations

import ast
import csv
import io
import json
import re
import tokenize
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from defusedxml import ElementTree as ET

MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_FILES = 8
MAX_MEMBER_BYTES = 40 * 1024 * 1024      # one decompressed XML part of an Office file
MAX_ROWS, MAX_COLS = 200, 30             # per sheet or table
IDEA_CHARS, DATA_CHARS = 12000, 12000    # what we hand back (the idea text box takes 20 000)

PROSE = {".pdf", ".docx", ".pptx", ".txt", ".md", ".markdown", ".tex", ".rst"}
SHEETS = {".xlsx", ".xlsm", ".csv", ".tsv"}
CODE = {".py", ".ipynb"}
SUPPORTED = PROSE | SHEETS | CODE
LEGACY = {".doc": ".docx", ".ppt": ".pptx", ".xls": ".xlsx"}


class IngestError(ValueError):
    """A file we cannot read; the message is safe to show to the user."""


@dataclass
class Table:
    name: str
    rows: list[list[str]]

    def markdown(self, max_rows: int = 40) -> str:
        rows = [r for r in self.rows if any(c.strip() for c in r)][:max_rows]
        if not rows:
            return ""
        width = max(len(r) for r in rows)
        rows = [[_cell(c) for c in r] + [""] * (width - len(r)) for r in rows]
        out = [f"{self.name}:", "| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
        out += ["| " + " | ".join(r) + " |" for r in rows[1:]]
        return "\n".join(out)


@dataclass
class Doc:
    name: str
    kind: str                              # pdf, docx, pptx, sheet, text, python, notebook
    idea: str = ""
    data: str = ""
    tables: list[Table] = field(default_factory=list)
    concepts: list[str] = field(default_factory=list)   # libraries and techniques seen in code
    warnings: list[str] = field(default_factory=list)
    chars: int = 0
    title: str = ""                        # when the file states one (LaTeX \title)


def _cell(c: str) -> str:
    return re.sub(r"\s+", " ", str(c)).replace("|", "/").strip()[:80]


# ------------------------------------------------------------------ section splitting (prose)
_HEAD = re.compile(
    r"^\s*(?:#{1,4}\s*)?(?:[IVX]+\.|\d+(?:\.\d+)*\.?)?\s*"
    r"(abstract|summary|introduction|background|motivation|problem( statement)?|related work|prior work|"
    r"method(s|ology)?|approach|proposed (method|approach)|model|architecture|framework|contributions?|"
    r"experiments?( and results)?|experimental (setup|results|evaluation)|setup|implementation( details)?|"
    r"results?( and discussion)?|evaluation|benchmarks?|ablations?( stud(y|ies))?|analysis|discussion|"
    r"datasets?|data|conclusions?( and future work)?|future work|limitations|references|bibliography|"
    r"acknowledge?ments?|appendix|supplementary( material)?)\s*:?\s*$", re.I)
_DATA_HEADS = re.compile(r"experiment|setup|implementation|result|evaluation|benchmark|ablation|analysis|dataset|^data$", re.I)
_DROP_HEADS = re.compile(r"reference|bibliograph|acknowledg|appendix|supplementary|related work|prior work", re.I)
_NUMERIC_LINE = re.compile(r"(-?\d+(?:\.\d+)?\s*%?.*){2,}")
_METRIC_WORDS = re.compile(r"\b(acc(uracy)?|f1|precision|recall|auc|roc|bleu|rouge|map|iou|miou|psnr|ssim|rmse|mae|mse|"
                           r"absrel|loss|perplexity|ppl|wer|cer|top-?[15]|error|score|latency|fps|throughput)\b", re.I)


def split_prose(text: str) -> tuple[str, str]:
    """(idea part, data part) of a paper-like text, by its section headings.
    Without recognisable headings: everything is idea text, and lines that look like
    measurements (numbers next to a metric name, or table rows) are copied to the data part."""
    lines = text.splitlines()
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in lines:
        s = line.strip()
        if s and len(s) < 70 and _HEAD.match(s):
            sections.append((s.lstrip("#").strip(), []))
        else:
            sections[-1][1].append(line)
    if len(sections) == 1:
        data = [ln for ln in lines if _looks_like_measurement(ln)]
        return text.strip(), "\n".join(data).strip()
    idea, data = [], []
    for head, body in sections:
        chunk = "\n".join(body).strip()
        if not chunk:
            continue
        if _DROP_HEADS.search(head):
            continue
        if head and _DATA_HEADS.search(head):
            data.append(f"{head}\n{chunk}")
        else:
            idea.append(f"{head}\n{chunk}" if head else chunk)
            data += [ln for ln in body if _looks_like_measurement(ln)]
    return "\n\n".join(idea).strip(), "\n".join(data).strip()


def _looks_like_measurement(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 300:
        return False
    if s.count("|") >= 2 and re.search(r"\d", s):
        return True
    return bool(_METRIC_WORDS.search(s) and re.search(r"\d+(\.\d+)?", s) and _NUMERIC_LINE.search(s + " 0"))


# ------------------------------------------------------------------ zip / XML helpers
def _zip(data: bytes, what: str) -> zipfile.ZipFile:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise IngestError(f"This {what} file is damaged or not really a {what} file.") from None
    total = 0
    for info in z.infolist():
        if info.file_size > MAX_MEMBER_BYTES:
            raise IngestError(f"This {what} file has a part that is too large to read safely.")
        total += info.file_size
    if total > 4 * MAX_MEMBER_BYTES:
        raise IngestError(f"This {what} file unpacks to too much data to read safely.")
    return z


def _xml(z: zipfile.ZipFile, name: str):
    try:
        return ET.fromstring(z.read(name))
    except KeyError:
        return None
    except ET.ParseError:
        raise IngestError("A part of this file is not valid XML.") from None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text_of(el, tag_t: str = "t") -> str:
    out: list[str] = []

    def walk(n):
        t = _local(n.tag)
        if t in ("Fallback", "rPh"):          # a second copy of a text box; phonetic hints in Excel
            return
        if t == tag_t and n.text:
            out.append(n.text)
        elif t == "tab":
            out.append("\t")
        elif t in ("br", "cr"):
            out.append("\n")
        for c in n:
            walk(c)
    walk(el)
    return "".join(out)


def _blocks(body):
    """Paragraphs and tables of a Word body, looking inside content controls (w:sdt)."""
    for el in body:
        if _local(el.tag) == "sdt":
            for c in el:
                if _local(c.tag) == "sdtContent":
                    yield from _blocks(c)
        else:
            yield el


# ------------------------------------------------------------------ readers
def read_pdf(data: bytes, name: str) -> Doc:
    from pypdf import PdfReader
    if not data.startswith(b"%PDF"):
        raise IngestError("That file is not a PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((pg.extract_text() or "") for pg in reader.pages[:60])
    except Exception:  # noqa: BLE001  (odd PDFs are common; say so plainly)
        raise IngestError("Could not read text from this PDF.") from None
    if len(text.strip()) < 20:
        raise IngestError("No text found in this PDF (scanned pages are not supported).")
    doc = Doc(name, "pdf", chars=len(text))
    doc.idea, doc.data = split_prose(text)
    if len(reader.pages) > 60:
        doc.warnings.append("Only the first 60 pages were read.")
    return doc


def read_docx(data: bytes, name: str) -> Doc:
    z = _zip(data, "Word")
    root = _xml(z, "word/document.xml")
    if root is None:
        raise IngestError("This Word file has no document body.")
    body = next((c for c in root if _local(c.tag) == "body"), root)
    lines: list[str] = []
    tables: list[Table] = []
    for el in _blocks(body):
        t = _local(el.tag)
        if t == "p":
            style = next((s.get(next(iter(s.attrib), "")) for s in el.iter() if _local(s.tag) == "pStyle"), "") or ""
            txt = _text_of(el).strip()
            if txt:
                lines.append(("# " + txt) if style.lower().startswith(("heading", "title")) else txt)
        elif t == "tbl":
            rows = [[_text_of(tc).strip() for tc in tr if _local(tc.tag) == "tc"]
                    for tr in el.iter() if _local(tr.tag) == "tr"]
            tables.append(Table(f"Table {len(tables) + 1}", [r[:MAX_COLS] for r in rows[:MAX_ROWS]]))
    text = "\n".join(lines)
    doc = Doc(name, "docx", tables=tables, chars=len(text))
    doc.idea, doc.data = split_prose(text)
    return doc


def read_pptx(data: bytes, name: str) -> Doc:
    z = _zip(data, "PowerPoint")
    slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                    key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
    parts, tables = [], []
    for i, sname in enumerate(slides, 1):
        root = _xml(z, sname)
        if root is None:
            continue
        paras = [_text_of(p).strip() for p in root.iter() if _local(p.tag) == "p"]
        paras = [p for p in paras if p]
        for tbl in (e for e in root.iter() if _local(e.tag) == "tbl"):
            rows = [[_text_of(tc).strip() for tc in tr if _local(tc.tag) == "tc"]
                    for tr in tbl.iter() if _local(tr.tag) == "tr"]
            tables.append(Table(f"Slide {i} table", rows[:MAX_ROWS]))
        if paras:
            parts.append(f"Slide {i}: " + paras[0] + ("\n" + "\n".join(paras[1:]) if len(paras) > 1 else ""))
    if not parts and not tables:
        raise IngestError("No text found on these slides.")
    text = "\n\n".join(parts)
    doc = Doc(name, "pptx", tables=tables, chars=len(text))
    # Slides rarely have section headings: results slides are recognised by their title.
    idea, data = [], []
    for part in parts:
        title = part.split("\n", 1)[0]
        (data if _DATA_HEADS.search(title) else idea).append(part)
        if not _DATA_HEADS.search(title):
            data += [ln for ln in part.splitlines()[1:] if _looks_like_measurement(ln)]
    doc.idea, doc.data = "\n\n".join(idea), "\n".join(data)
    return doc


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref or "")
    n = 0
    for ch in (letters.group(0) if letters else "A"):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def read_xlsx(data: bytes, name: str) -> Doc:
    z = _zip(data, "Excel")
    shared: list[str] = []
    ss = _xml(z, "xl/sharedStrings.xml")
    if ss is not None:
        shared = [_text_of(si) for si in ss if _local(si.tag) == "si"]
    wb = _xml(z, "xl/workbook.xml")
    rels = _xml(z, "xl/_rels/workbook.xml.rels")
    targets = {r.get("Id"): r.get("Target", "") for r in (rels if rels is not None else [])}
    sheets: list[tuple[str, str]] = []
    if wb is not None:
        for s in wb.iter():
            if _local(s.tag) == "sheet":
                rid = next((v for k, v in s.attrib.items() if _local(k) == "id"), "")
                tgt = targets.get(rid, "")
                path = tgt.lstrip("/") if tgt.startswith("/") else "xl/" + tgt
                sheets.append((s.get("name", "Sheet"), str(PurePosixPath(path))))
    if not sheets:
        sheets = [(PurePosixPath(n).stem, n) for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
    tables = []
    for sname, path in sheets[:12]:
        root = _xml(z, path)
        if root is None:
            continue
        grid: list[list[str]] = []
        for row in (r for r in root.iter() if _local(r.tag) == "row"):
            if len(grid) >= MAX_ROWS:
                break
            vals: dict[int, str] = {}
            for c in (c for c in row if _local(c.tag) == "c"):
                col = _col_index(c.get("r", ""))
                if col >= MAX_COLS:
                    continue
                t = c.get("t", "")
                v = next((x.text or "" for x in c if _local(x.tag) == "v"), "")
                if t == "s" and v.isdigit() and int(v) < len(shared):
                    v = shared[int(v)]
                elif t == "inlineStr":
                    v = _text_of(c)
                elif t == "b":
                    v = "TRUE" if v == "1" else "FALSE"
                elif re.fullmatch(r"-?\d+\.\d{7,}", v):
                    v = f"{float(v):.6g}"          # float noise from Excel: 0.1120000001 -> 0.112
                vals[col] = v
            if vals:
                grid.append([vals.get(i, "") for i in range(max(vals) + 1)])
        if grid:
            tables.append(Table(f"Sheet “{sname}”", grid))
    if not tables:
        raise IngestError("This spreadsheet has no cells with values.")
    doc = Doc(name, "sheet", tables=tables, chars=sum(len(r) for t in tables for r in t.rows))
    return doc


def read_csv(data: bytes, name: str) -> Doc:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel_tab if name.lower().endswith(".tsv") else csv.excel
    rows = [r[:MAX_COLS] for _, r in zip(range(MAX_ROWS), csv.reader(io.StringIO(text), dialect))]
    if not rows:
        raise IngestError("This file has no rows.")
    return Doc(name, "sheet", tables=[Table(PurePosixPath(name).stem, rows)], chars=len(text))


def read_text(data: bytes, name: str) -> Doc:
    text = _decode(data)
    title = ""
    if name.lower().endswith(".tex"):
        text, title = _clean_tex(text)
    if not text.strip():
        raise IngestError("This file is empty.")
    doc = Doc(name, "text", chars=len(text), title=title)
    doc.idea, doc.data = split_prose(text)
    return doc


def _decode(data: bytes) -> str:
    """UTF-8 (with or without BOM), UTF-16 only when its BOM says so, else Windows-1252 (Excel's CSV export)."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _clean_tex(text: str) -> tuple[str, str]:
    """LaTeX source to plain prose: (text, title). Section headings stay as lines of their own."""
    m = re.search(r"\\title\s*(?:\[[^\]]*\])?\s*\{((?:[^{}]|\{[^{}]*\})*)\}", text)
    title = ""
    if m:
        title = re.sub(r"\\\\|\\[a-zA-Z]+\*?|[{}]", " ", m.group(1))
        title = re.sub(r"\s+", " ", title).strip()
    text = re.sub(r"(?m)(?<!\\)%.*$", "", text)                          # comments
    if r"\begin{document}" in text:
        text = text.split(r"\begin{document}", 1)[1]                    # drop the preamble
    text = text.split(r"\end{document}", 1)[0]
    text = re.sub(r"(?m)^\s*\\(?:sub)*section\*?\{([^}]*)\}", r"\1", text)
    text = re.sub(r"\\(?:title|author|date|thanks|footnote)\s*(?:\[[^\]]*\])?\{(?:[^{}]|\{[^{}]*\})*\}", "", text)
    text = re.sub(r"\\(?:cite[tp]?|ref|eqref|label|autoref|[cC]ref)\*?(?:\[[^\]]*\])?\{[^}]*\}", "", text)
    text = re.sub(r"\\(?:textbf|textit|emph|texttt|underline)\{([^}]*)\}", r"\1", text)
    text = re.sub(r"\\(?:begin|end)\{[^}]*\}(?:\[[^\]]*\])?|\\(?:maketitle|centering|hline|toprule|midrule|bottomrule|item)\b",
                  "", text)
    text = text.replace("\\\\", "\n").replace("&", " | ").replace("~", " ")
    text = re.sub(r" +([.,;:])", r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip(), title


# ------------------------------------------------------------------ code
# Libraries say a lot about the approach. Only names, never versions or paths, are reported.
LIBRARY_HINTS = {
    "torch": "deep learning (PyTorch)", "tensorflow": "deep learning (TensorFlow)", "keras": "deep learning (Keras)",
    "jax": "deep learning (JAX)", "flax": "deep learning (JAX/Flax)", "transformers": "pretrained transformer models",
    "peft": "parameter-efficient fine-tuning", "trl": "reinforcement learning from feedback for language models",
    "diffusers": "diffusion models", "timm": "pretrained vision models", "torchvision": "computer vision",
    "sklearn": "classical machine learning (scikit-learn)", "xgboost": "gradient-boosted trees",
    "lightgbm": "gradient-boosted trees", "catboost": "gradient-boosted trees", "statsmodels": "statistical modelling",
    "scipy": "scientific computing", "networkx": "graph analysis", "torch_geometric": "graph neural networks",
    "dgl": "graph neural networks", "gym": "reinforcement learning", "gymnasium": "reinforcement learning",
    "stable_baselines3": "reinforcement learning", "cv2": "image processing (OpenCV)", "PIL": "image processing",
    "librosa": "audio signal processing", "nltk": "natural language processing", "spacy": "natural language processing",
    "langchain": "LLM application pipelines", "openai": "LLM API calls", "anthropic": "LLM API calls",
    "faiss": "vector similarity search", "sentence_transformers": "sentence embeddings", "pandas": "tabular data",
    "geopandas": "geospatial data", "rasterio": "remote sensing rasters", "pymc": "Bayesian inference",
    "numpyro": "Bayesian inference", "optuna": "hyperparameter search", "ray": "distributed computing",
    "qiskit": "quantum computing", "rdkit": "cheminformatics", "biopython": "bioinformatics", "Bio": "bioinformatics",
    "mne": "EEG/MEG signal processing", "nibabel": "neuroimaging", "monai": "medical imaging",
}
_BOILER_COMMENT = re.compile(r"^(#\s*)?(todo|fixme|noqa|type:|pylint|-\*-|!|%%|in\[|coding[:=])", re.I)


@dataclass
class CodeFacts:
    docstrings: list[str] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)       # classes and functions, in order
    imports: list[str] = field(default_factory=list)
    hyper: list[str] = field(default_factory=list)       # UPPER_CASE = 0.001 style constants and argparse defaults


def analyse_code(src: str) -> CodeFacts:
    f = CodeFacts()
    try:
        tree = ast.parse(src)
    except SyntaxError:
        tree = None
    if tree is not None:
        mod = ast.get_docstring(tree)
        if mod:
            f.docstrings.append(mod.strip())
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                f.names.append(("class " if isinstance(node, ast.ClassDef) else "") + node.name)
                d = ast.get_docstring(node)
                if d and len(d.split()) >= 4:
                    f.docstrings.append(f"{node.name}: {d.strip().splitlines()[0]}")
            elif isinstance(node, ast.Import):
                f.imports += [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                f.imports.append(node.module.split(".")[0])
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                n = node.targets[0].id
                if n.isupper() and isinstance(node.value, ast.Constant) and isinstance(node.value.value, (int, float, str)):
                    v = node.value.value
                    if not isinstance(v, str) or len(v) < 40:
                        f.hyper.append(f"{n} = {v!r}")
            elif (isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_argument"
                  and node.args and isinstance(node.args[0], ast.Constant)):
                default = next((k.value for k in node.keywords if k.arg == "default"), None)
                helps = next((k.value for k in node.keywords if k.arg == "help"), None)
                bits = [str(node.args[0].value)]
                if isinstance(default, ast.Constant):
                    bits.append(f"= {default.value!r}")
                if isinstance(helps, ast.Constant) and isinstance(helps.value, str):
                    bits.append(f"({helps.value[:80]})")
                f.hyper.append(" ".join(bits))
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                c = tok.string.lstrip("#").strip()
                if len(c.split()) >= 4 and not _BOILER_COMMENT.match(c):
                    f.comments.append(c)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        f.comments += [ln.strip().lstrip("#").strip() for ln in src.splitlines()
                       if ln.strip().startswith("#") and len(ln.split()) >= 5]
    f.imports = list(dict.fromkeys(i for i in f.imports if i))
    f.names = list(dict.fromkeys(n for n in f.names if not n.startswith("_")))
    return f


def _code_summary(facts: CodeFacts, prose: list[str]) -> tuple[str, list[str]]:
    concepts = list(dict.fromkeys(LIBRARY_HINTS[i] for i in facts.imports if i in LIBRARY_HINTS))
    parts = []
    if prose:
        parts.append("\n".join(prose))
    if facts.docstrings:
        parts.append("What the code says it does:\n" + "\n".join(f"- {d}" for d in facts.docstrings[:25]))
    if concepts:
        parts.append("Techniques used (from the libraries it imports): " + "; ".join(concepts) + ".")
    if facts.names:
        parts.append("Main parts of the code: " + ", ".join(_humanise(n) for n in facts.names[:30]) + ".")
    if facts.comments:
        parts.append("Notes in the code:\n" + "\n".join(f"- {c}" for c in facts.comments[:25]))
    if facts.hyper:
        parts.append("Settings: " + "; ".join(facts.hyper[:20]) + ".")
    return "\n\n".join(parts), concepts


def _humanise(name: str) -> str:
    """train_radar_depth -> train radar depth; RadarDepthNet -> Radar Depth Net."""
    cls = name.startswith("class ")
    n = name[6:] if cls else name
    n = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", n).replace("_", " ").strip()
    return (n + " (class)") if cls else n


def read_python(data: bytes, name: str) -> Doc:
    src = _decode(data)
    facts = analyse_code(src)
    doc = Doc(name, "python", chars=len(src))
    doc.idea, doc.concepts = _code_summary(facts, [])
    # printed or logged results that are written into the source (rare, but cheap to look for)
    doc.data = "\n".join(ln.strip() for ln in src.splitlines() if ln.strip().startswith("#") and _looks_like_measurement(ln))
    if not doc.idea:
        doc.warnings.append("No docstrings, comments or functions found: the code says little about the idea.")
    return doc


def read_notebook(data: bytes, name: str) -> Doc:
    try:
        nb = json.loads(_decode(data))
        cells = nb["cells"] if "cells" in nb else nb["worksheets"][0]["cells"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise IngestError("This is not a readable Jupyter notebook.") from None
    prose, code, outputs = [], [], []
    for c in cells[:500]:
        src = c.get("source", c.get("input", ""))          # nbformat 4, or 3
        src = "".join(src) if isinstance(src, list) else str(src)
        if c.get("cell_type") == "markdown":
            prose.append(re.sub(r"!\[[^\]]*\]\([^)]*\)", "", src).strip())
        elif c.get("cell_type") == "code":
            code.append("\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith(("%", "!"))))
            for o in c.get("outputs", []) or []:
                txt = o.get("text") or (o.get("data") or {}).get("text/plain") or ""
                txt = "".join(txt) if isinstance(txt, list) else str(txt)
                txt = re.sub(r"\x1b\[[0-9;]*m", "", txt)       # colour codes from progress bars
                outputs += [ln.rstrip() for ln in txt.splitlines()
                            if ln.strip() and not re.search(r"it/s\]|s/it\]|\d+%\|", ln)]   # drop tqdm bars
    facts = analyse_code("\n\n".join(code))
    doc = Doc(name, "notebook", chars=sum(map(len, prose)) + sum(map(len, code)))
    md_idea, md_data = split_prose("\n\n".join(p for p in prose if p))
    doc.idea, doc.concepts = _code_summary(facts, [md_idea] if md_idea else [])
    measured = [ln for ln in outputs if _looks_like_measurement(ln) or advice_metric(ln)]
    doc.data = "\n".join(x for x in [md_data, "\n".join(measured[-120:])] if x).strip()
    return doc


def advice_metric(line: str) -> bool:
    from .pipeline.advice import parse_metrics
    return bool(parse_metrics(line))


# ------------------------------------------------------------------ entry points
READERS = {".pdf": read_pdf, ".docx": read_docx, ".pptx": read_pptx, ".xlsx": read_xlsx, ".xlsm": read_xlsx,
           ".csv": read_csv, ".tsv": read_csv, ".py": read_python, ".ipynb": read_notebook}


def read_file(name: str, data: bytes) -> Doc:
    ext = PurePosixPath(name.lower()).suffix
    if ext in LEGACY:
        raise IngestError(f"{name}: older {ext} files are not supported. Save it as {LEGACY[ext]} and upload again.")
    if ext not in SUPPORTED:
        raise IngestError(f"{name}: this file type is not supported. Use PDF, Word, PowerPoint, Excel, CSV, "
                          "Python, Jupyter notebook, Markdown, LaTeX or plain text.")
    if len(data) > MAX_FILE_BYTES:
        raise IngestError(f"{name} is larger than 15 MB.")
    reader = READERS.get(ext, read_text)
    try:
        doc = reader(data, name)
    except IngestError as e:
        raise IngestError(f"{name}: {e}") from None
    if not (doc.idea.strip() or doc.data.strip() or any(t.markdown() for t in doc.tables) or doc.concepts):
        raise IngestError(f"{name}: nothing readable was found in this file.")
    return doc


@dataclass
class Material:
    docs: list[Doc]
    idea_text: str
    data_text: str
    title: str
    concepts: list[str]


def combine(docs: list[Doc]) -> Material:
    """Join several files into one idea text and one data text, each file under its own name."""
    many = len(docs) > 1
    idea_parts, data_parts = [], []
    for d in docs:
        if d.idea.strip():
            idea_parts.append((f"[{d.name}]\n" if many else "") + _squeeze(d.idea))
        tables = "\n\n".join(t.markdown() for t in d.tables if t.markdown())
        data = "\n\n".join(x for x in (_squeeze(d.data), tables) if x.strip())
        if data:
            data_parts.append((f"[{d.name}]\n" if many or d.idea else "") + data)
    idea = _fit("\n\n".join(idea_parts), IDEA_CHARS)
    data = _fit("\n\n".join(data_parts), DATA_CHARS)
    concepts = list(dict.fromkeys(c for d in docs for c in d.concepts))
    return Material(docs, idea, data, _title(docs, idea), concepts)


def _squeeze(s: str) -> str:
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"-\n(?=[a-z])", "", s)          # words broken across PDF lines
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def _fit(s: str, n: int) -> str:
    if len(s) <= n:
        return s
    cut = s.rfind("\n", 0, n)
    return s[:cut if cut > n * 0.7 else n].rstrip() + "\n[…shortened]"


# Lines at the top of papers that are not the title: arXiv stamps, DOIs, links, e-mail, dates, journal lines.
_NOT_TITLE = re.compile(r"arxiv:|doi[:.]|https?://|www\.|@|\\[a-zA-Z]|^\d|preprint|proceedings|conference|journal|"
                        r"copyright|licen[cs]e|vol\.|pp\.|issn|submitted|accepted|published", re.I)


def _title(docs: list[Doc], idea: str) -> str:
    for d in docs:
        if d.title:
            return d.title[:200]
    for line in idea.splitlines():
        s = re.sub(r"^Slide \d+:\s*", "", line.strip(" #[]-•*	"))
        if 12 <= len(s) <= 120 and not _HEAD.match(s) and not s.lower().startswith(("slide", "what the code", "techniques used")) \
                and not _NOT_TITLE.search(s) and not any(s == d.name for d in docs):
            return s.rstrip(".:")
    return PurePosixPath(docs[0].name).stem.replace("_", " ").replace("-", " ").strip() if docs else ""
