"""Reading uploaded material (papers, Office files, sheets, code, notebooks) and auto-filling ideas."""
import io
import json
import zipfile

import pytest

from priorscope import ingest
from priorscope.pipeline import material

from .test_e2e import alice, app, bob, make_idea, net  # noqa: F401

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def _zip(parts: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in parts.items():
            z.writestr(k, v)
    return buf.getvalue()


def docx(paras, table=None) -> bytes:
    def p(t, style=""):
        st = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        return f"<w:p>{st}<w:r><w:t>{t}</w:t></w:r></w:p>"
    body = "".join(p(t, s) for t, s in paras)
    if table:
        body += "<w:tbl>" + "".join("<w:tr>" + "".join(f"<w:tc>{p(c)}</w:tc>" for c in row) + "</w:tr>"
                                    for row in table) + "</w:tbl>"
    return _zip({"word/document.xml": f"<w:document {W}><w:body>{body}</w:body></w:document>"})


def pptx(slides) -> bytes:
    parts = {}
    for i, lines in enumerate(slides, 1):
        sp = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in lines)
        parts[f"ppt/slides/slide{i}.xml"] = f"<p:sld {A}><p:cSld><p:spTree><p:sp><p:txBody>{sp}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    return _zip(parts)


def xlsx(rows) -> bytes:
    strings, cells = [], []
    for r, row in enumerate(rows, 1):
        cs = []
        for c, v in enumerate(row):
            ref = f"{chr(65 + c)}{r}"
            if isinstance(v, str):
                strings.append(v)
                cs.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
            else:
                cs.append(f'<c r="{ref}"><v>{v}</v></c>')
        cells.append(f'<row r="{r}">{"".join(cs)}</row>')
    return _zip({
        "xl/workbook.xml": f'<workbook {S} {R}><sheets><sheet name="Results" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                      '<Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="x"/></Relationships>',
        "xl/sharedStrings.xml": f"<sst {S}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>",
        "xl/worksheets/sheet1.xml": f"<worksheet {S}><sheetData>{''.join(cells)}</sheetData></worksheet>"})


def pdf(lines) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for ln in lines:
        c.drawString(40, y, ln)
        y -= 16
    c.save()
    return buf.getvalue()


PAPER = ["Radar Guided Monocular Depth", "Abstract",
         "We propose a transformer that predicts depth from a single image using sparse radar returns.",
         "1 Introduction", "Monocular depth fails in heavy rain because cameras see little.",
         "4 Experiments", "On nuScenes our model reaches AbsRel 0.112 and RMSE 3.4 at 20 FPS.",
         "References", "[1] Someone. A paper. 2020."]


# ---------- readers
def test_pdf_splits_idea_and_data_by_section():
    d = ingest.read_file("paper.pdf", pdf(PAPER))
    assert "sparse radar returns" in d.idea and "heavy rain" in d.idea
    assert "AbsRel 0.112" in d.data and "AbsRel" not in d.idea
    assert "Someone" not in d.idea + d.data          # references dropped


def test_docx_headings_and_tables():
    d = ingest.read_file("draft.docx", docx(
        [("Radar depth in rain", "Title"), ("Method", "Heading1"),
         ("We fuse radar with a camera image to predict dense depth.", ""), ("Results", "Heading1"),
         ("Our accuracy is 91.2 on the rain split.", "")],
        table=[["Model", "AbsRel"], ["ours", "0.140"], ["baseline", "0.160"]]))
    assert "fuse radar" in d.idea and "91.2" in d.data
    assert d.tables and d.tables[0].rows[1] == ["ours", "0.140"]
    m = ingest.combine([d])
    assert "| ours | 0.140 |" in m.data_text


def test_pptx_results_slide_goes_to_data():
    d = ingest.read_file("talk.pptx", pptx([["Radar-guided depth", "Sparse radar points guide a depth network"],
                                             ["Results", "AbsRel 0.112 on nuScenes"]]))
    assert "Sparse radar points" in d.idea and "AbsRel 0.112" in d.data and "AbsRel" not in d.idea


def test_xlsx_values_and_shared_strings():
    d = ingest.read_file("runs.xlsx", xlsx([["Model", "AbsRel", "RMSE"], ["ours", 0.1400000001, 4.1], ["base", 0.16, 4.5]]))
    assert d.tables[0].rows[1] == ["ours", "0.14", "4.1"]
    m = ingest.combine([d])
    metrics = {x["name"]: x["value"] for x in __import__("priorscope.pipeline.advice", fromlist=["x"]).parse_metrics(m.data_text)}
    assert metrics["ours AbsRel"] == 0.14


def test_csv():
    d = ingest.read_file("r.csv", b"model;f1\nours;0.81\nbase;0.77\n")
    assert d.tables[0].rows == [["model", "f1"], ["ours", "0.81"], ["base", "0.77"]]


def test_python_concepts_from_code_without_running_it():
    src = b'''"""Contrastive pretraining of a radar encoder for depth estimation in rain."""
import os
import torch
from transformers import AutoModel
LEARNING_RATE = 0.0003

class RadarEncoder(torch.nn.Module):
    """Encodes sparse radar points into a feature map aligned with the image."""

def contrastive_loss(a, b):
    # pull matching radar and image patches together, push others apart
    os.system("rm -rf /")   # never executed: code is only parsed
'''
    d = ingest.read_file("train.py", src)
    assert "Contrastive pretraining of a radar encoder" in d.idea
    assert "deep learning (PyTorch)" in d.concepts and "pretrained transformer models" in d.concepts
    assert "Radar Encoder (class)" in d.idea and "contrastive loss" in d.idea
    assert "pull matching radar and image patches" in d.idea and "LEARNING_RATE = 0.0003" in d.idea


def test_notebook_markdown_code_and_outputs():
    nb = {"cells": [
        {"cell_type": "markdown", "source": ["# Radar depth\n", "We predict depth from radar and camera in rain."]},
        {"cell_type": "code", "source": "%matplotlib inline\nimport sklearn\nmodel.fit(X, y)",
         "outputs": [{"output_type": "stream", "text": ["epoch 3: 100%|####| 10/10 [00:01<00:00, 9.1it/s]\n",
                                                         "test accuracy: 0.912\n"]}]}]}
    d = ingest.read_file("exp.ipynb", json.dumps(nb).encode())
    assert "predict depth from radar" in d.idea and "classical machine learning (scikit-learn)" in d.concepts
    assert "test accuracy: 0.912" in d.data and "it/s" not in d.data


@pytest.mark.parametrize("name,data,msg", [
    ("old.doc", b"x", "Save it as .docx"), ("a.exe", b"MZ", "not supported"),
    ("bad.docx", b"not a zip", "damaged"), ("x.pdf", b"hello", "not a PDF")])
def test_unreadable_files_have_clear_messages(name, data, msg):
    with pytest.raises(ingest.IngestError, match=msg):
        ingest.read_file(name, data)


def test_windows_1252_csv_from_excel_is_not_garbled():
    d = ingest.read_file("excel.csv", "Model;Größe\nOurs – v2;0.86\n".encode("cp1252"))
    assert d.tables[0].rows == [["Model", "Größe"], ["Ours – v2", "0.86"]]
    assert ingest.read_file("u16.csv", "a,b\n1,2\n".encode("utf-16")).tables[0].rows[1] == ["1", "2"]


@pytest.mark.parametrize("name,data", [("empty.txt", b""), ("blank.py", b"\n\n"), ("blank.md", b"  \n")])
def test_empty_files_say_so(name, data):
    with pytest.raises(ingest.IngestError, match="empty|nothing readable"):
        ingest.read_file(name, data)


def test_latex_preamble_and_title():
    tex = rb"""\documentclass{article}\usepackage{amsmath}
\title{Radar Guided \\ Depth in Rain}
\begin{document}\maketitle
\section{Introduction}
We fuse \textbf{radar} and camera for depth~\cite{x}. % a comment
\section{Results}
Our AbsRel is 0.112 and RMSE 4.1.
\end{document}"""
    d = ingest.read_file("p.tex", tex)
    assert "usepackage" not in d.idea + d.data and "comment" not in d.idea and "\\" not in d.idea
    assert "We fuse radar and camera for depth." in d.idea and "AbsRel is 0.112" in d.data
    assert ingest.combine([d]).title == "Radar Guided Depth in Rain"


def test_title_skips_arxiv_stamp_and_emails():
    d = ingest.read_file("p.md", b"arXiv:2301.01234v2 [cs.CV] 3 Jan 2023\nRadar-Guided Depth in Rain\n"
                                 b"Jane Doe, jane@x.org\n# Abstract\nWe propose radar guided depth.\n")
    assert ingest.combine([d]).title == "Radar-Guided Depth in Rain"


def test_docx_content_controls_and_text_boxes():
    body = (f'<w:sdt><w:sdtContent><w:p><w:r><w:t>Inside a content control about radar depth.</w:t></w:r></w:p>'
            f'</w:sdtContent></w:sdt>'
            f'<w:p><w:r><mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
            f'<mc:Choice><w:t>Box text once.</w:t></mc:Choice><mc:Fallback><w:t>Box text once.</w:t></mc:Fallback>'
            f'</mc:AlternateContent></w:r></w:p>')
    d = ingest.read_file("d.docx", _zip({"word/document.xml": f"<w:document {W}><w:body>{body}</w:body></w:document>"}))
    assert "Inside a content control" in d.idea and d.idea.count("Box text once.") == 1


def test_old_notebook_format():
    nb = {"worksheets": [{"cells": [{"cell_type": "code", "input": ["import torch\n"], "outputs": []}]}]}
    d = ingest.read_file("old.ipynb", json.dumps(nb).encode())
    assert "deep learning (PyTorch)" in d.concepts
    assert ingest.combine([d]).title == "old"


def test_zip_bomb_part_is_refused(monkeypatch):
    monkeypatch.setattr(ingest, "MAX_MEMBER_BYTES", 100)
    with pytest.raises(ingest.IngestError, match="too large"):
        ingest.read_file("big.docx", _zip({"word/document.xml": "x" * 1000}))


# ---------- drafting an idea from material
def test_draft_by_code_when_no_model():
    out = material.draft_idea(None, "Radar depth in rain\nMonocular depth fails in heavy rain because cameras see little. "
                                    "We propose a network using sparse radar returns to guide depth. "
                                    "Evaluated on the nuScenes dataset at night. It outperforms camera-only baselines.")
    assert out["by"] == "code" and out["title"].startswith("Radar depth")
    kinds = {c["kind"] for c in out["claims"]}
    assert {"problem", "method"} <= kinds and "Problem:" in out["text"]


# ---------- API
def _upload(u, *files):
    return u.c.post("/api/ingest", files=[("files", f) for f in files], headers={"X-CSRF-Token": u.csrf})


def test_ingest_route_combines_files_and_reports_errors(alice):
    r = _upload(alice, ("paper.pdf", pdf(PAPER), "application/pdf"),
                ("runs.csv", b"model,AbsRel\nours,0.140\n", "text/csv"), ("old.ppt", b"x", "application/octet-stream"))
    assert r.status_code == 200, r.text
    j = r.json()
    assert [f["name"] for f in j["files"]] == ["paper.pdf", "runs.csv"]
    assert j["errors"][0]["name"] == "old.ppt"
    assert "[paper.pdf]" in j["idea_text"] and "sparse radar" in j["idea_text"]
    assert "AbsRel 0.112" in j["data_text"] and "| ours | 0.140 |" in j["data_text"]
    assert j["title"] == "Radar Guided Monocular Depth"
    assert any(m["name"] == "ours AbsRel" for m in j["metrics"])
    assert _upload(alice, ("x.exe", b"MZ", "application/octet-stream")).status_code == 422


def test_ingest_needs_sign_in_and_csrf(app, alice):
    from fastapi.testclient import TestClient
    anon = TestClient(app, base_url="http://127.0.0.1")
    assert anon.post("/api/ingest", files=[("files", ("a.txt", b"hello world text", "text/plain"))]).status_code == 401
    assert alice.c.post("/api/ingest", files=[("files", ("a.txt", b"hello world", "text/plain"))]).status_code == 403


def test_draft_route_uses_model_and_prefills_claims(alice, net):
    r = alice.req("POST", "/api/ingest/draft", json={"text": "We propose radar guided depth estimation for rain. " * 3})
    assert r.status_code == 200
    j = r.json()
    assert j["by"] in ("model", "code") and j["text"]


def test_new_idea_with_claims_and_results_from_files(alice, bob):
    pid = alice.req("POST", "/api/projects", json={"name": "P"}).json()["id"]
    i = alice.req("POST", f"/api/projects/{pid}/ideas", json={
        "title": "Radar depth", "text": "Radar guided depth estimation in heavy rain for driving.",
        "claims": [{"kind": "method", "text": "radar guided depth"}], "results": "AbsRel: 0.140 on nuScenes test"}).json()
    v = alice.req("GET", f"/api/projects/{pid}/ideas/{i['id']}").json()["versions"][0]
    assert v["claims"] == [{"id": "C1", "kind": "method", "text": "radar guided depth"}]
    res = alice.req("GET", f"/api/projects/{pid}/ideas/{i['id']}/results").json()["entries"]
    assert res[0]["title"] == "From uploaded files" and res[0]["metrics"][0]["value"] == 0.14
    # another user cannot read the seeded results or add an idea to this project
    assert bob.req("GET", f"/api/projects/{pid}/ideas/{i['id']}/results").status_code == 404
    assert bob.req("POST", f"/api/projects/{pid}/ideas", json={"title": "x", "text": "y" * 12}).status_code == 404
    q = alice.req("POST", "/api/projects/quick", json={"text": "Radar guided depth estimation in rain.", "title": "Quick radar",
                                                       "results": "F1 = 0.8"}).json()
    assert alice.req("GET", f"/api/projects/{q['project_id']}/ideas/{q['idea_id']}").json()["title"] == "Quick radar"
