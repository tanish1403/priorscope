"""Reference formatting: BibTeX, RIS, CSL-JSON and plain-text citations from paper records.

Pure functions, no network. Fields that are unknown are left out rather than guessed."""
from __future__ import annotations

import json
import re
import unicodedata

from .venues import classify

_TEX = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
        "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def _tex(s: str) -> str:
    return "".join(_TEX.get(c, c) for c in (s or "")).replace("\n", " ").strip()


def _ascii(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()


def _split_name(a: str) -> tuple[str, str]:
    a = re.sub(r"\s+", " ", (a or "").strip())
    if "," in a:
        fam, _, giv = a.partition(",")
        return fam.strip(), giv.strip()
    parts = a.split(" ")
    return (parts[-1], " ".join(parts[:-1])) if len(parts) > 1 else (a, "")


def entry_type(p: dict) -> str:
    kind = classify(p.get("venue", ""))["kind"]
    if kind == "preprint" or (not p.get("venue") and p.get("arxiv_id")):
        return "preprint"
    return {"conference": "inproceedings", "journal": "article"}.get(kind, "misc")


def cite_keys(papers: list[dict]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for p in papers:
        fam = re.sub(r"[^A-Za-z]", "", _ascii(_split_name((p.get("authors") or ["anon"])[0])[0])) or "anon"
        word = next((w for w in re.findall(r"[A-Za-z]{4,}", _ascii(p.get("title", ""))) if w.lower() not in
                     {"with", "from", "that", "this", "using", "towards", "toward", "about"}), "paper")
        base = f"{fam.lower()}{p.get('year') or ''}{word.lower()}"
        n = seen.get(base, 0)
        seen[base] = n + 1
        out.append(base + (chr(ord("a") + n) if n else ""))
    return out


def to_bibtex(papers: list[dict]) -> str:
    out = []
    for p, key in zip(papers, cite_keys(papers)):
        t = entry_type(p)
        venue = classify(p.get("venue", ""))
        auth = [a for a in (p.get("authors") or []) if a]
        f: list[tuple[str, str]] = [("title", "{" + _tex(p.get("title", "")) + "}")]    # double braces keep capitals
        if auth:
            f.append(("author", " and ".join(_tex(a) for a in auth)))
        if p.get("year"):
            f.append(("year", str(p["year"])))
        if t == "article" and p.get("venue"):
            f.append(("journal", _tex(p["venue"])))
        elif t == "inproceedings" and p.get("venue"):
            f.append(("booktitle", _tex(p["venue"])))
        elif t == "preprint":
            t = "misc"
            if p.get("arxiv_id"):
                f += [("eprint", _tex(p["arxiv_id"])), ("archiveprefix", "arXiv")]
            f.append(("howpublished", "arXiv preprint"))
        elif p.get("venue"):
            f.append(("howpublished", _tex(p["venue"])))
        if p.get("doi"):
            f.append(("doi", _tex(p["doi"])))
        if p.get("url") and str(p["url"]).startswith(("http://", "https://")):
            f.append(("url", p["url"].replace("{", "%7B").replace("}", "%7D")))
        _ = venue
        out.append("@" + t + "{" + key + ",\n" + ",\n".join(f"  {k} = {{{v}}}" for k, v in f) + "\n}")
    return "\n\n".join(out) + ("\n" if out else "")


def to_ris(papers: list[dict]) -> str:
    out = []
    for p in papers:
        t = entry_type(p)
        L = ["TY  - " + {"article": "JOUR", "inproceedings": "CPAPER", "preprint": "UNPB"}.get(t, "GEN"),
             "TI  - " + (p.get("title") or "").replace("\n", " ")]
        L += ["AU  - " + a for a in (p.get("authors") or []) if a]
        if p.get("year"):
            L.append(f"PY  - {p['year']}")
        if p.get("venue"):
            L.append("T2  - " + p["venue"].replace("\n", " "))
        if p.get("doi"):
            L.append("DO  - " + p["doi"])
        if p.get("url"):
            L.append("UR  - " + p["url"])
        if p.get("abstract"):
            L.append("AB  - " + p["abstract"].replace("\n", " ")[:1500])
        L.append("ER  - ")
        out.append("\r\n".join(L))
    return "\r\n\r\n".join(out) + ("\r\n" if out else "")


def to_csl_json(papers: list[dict]) -> str:
    items = []
    for p, key in zip(papers, cite_keys(papers)):
        t = entry_type(p)
        it: dict = {"id": key, "type": {"article": "article-journal", "inproceedings": "paper-conference",
                                         "preprint": "article"}.get(t, "document"), "title": p.get("title", ""),
                    "author": [{"family": f, "given": g} for f, g in (_split_name(a) for a in (p.get("authors") or []) if a)]}
        if p.get("year"):
            it["issued"] = {"date-parts": [[int(p["year"])]]}
        if p.get("venue"):
            it["container-title"] = p["venue"]
        for k, src in (("DOI", "doi"), ("URL", "url")):
            if p.get(src):
                it[k] = p[src]
        items.append(it)
    return json.dumps(items, indent=2, ensure_ascii=False) + "\n"


def to_text(papers: list[dict]) -> str:
    """Simple author-year reference list (not a formal style guide; use BibTeX/CSL with your style for submission)."""
    lines = []
    for p in papers:
        au = [a for a in (p.get("authors") or []) if a]
        names = ", ".join(f"{_split_name(a)[0]}, {''.join(w[0] + '.' for w in _split_name(a)[1].split() if w)}".strip(", ")
                          for a in au[:6]) + (", et al." if len(au) > 6 else "")
        parts = [names or "Unknown author", f"({p.get('year') or 'n.d.'}).", (p.get("title") or "").rstrip(".") + ".",
                 (p["venue"] + ".") if p.get("venue") else "", ("https://doi.org/" + p["doi"]) if p.get("doi") else p.get("url", "")]
        lines.append(" ".join(x for x in parts if x))
    return "\n\n".join(lines) + ("\n" if lines else "")


FORMATS = {"bibtex": (to_bibtex, "application/x-bibtex", "bib"), "ris": (to_ris, "application/x-research-info-systems", "ris"),
           "csl": (to_csl_json, "application/json", "json"), "text": (to_text, "text/plain", "txt")}
