"""arXiv, Crossref, OpenAlex and Semantic Scholar adapters."""
from __future__ import annotations

import re
from urllib.parse import quote

from defusedxml import ElementTree as ET

from .base import PaperRec, Source, SourceError, TERMS, clean_doi

_NS = {"a": "http://www.w3.org/2005/Atom", "ax": "http://arxiv.org/schemas/atom"}


def _ws(s: str | None) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


class ArXiv(Source):
    name = "arxiv"

    def search(self, query, limit=20):
        r = self.get("https://export.arxiv.org/api/query",
                     {"search_query": f"all:{query}", "start": 0, "max_results": limit,
                      "sortBy": "relevance"})
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError:
            raise SourceError("arxiv: malformed response") from None
        out = []
        for e in root.findall("a:entry", _NS):
            id_url = _ws(e.findtext("a:id", namespaces=_NS))
            m = re.search(r"arxiv\.org/abs/(.+)$", id_url)
            if not m:
                continue
            aid = re.sub(r"v\d+$", "", m.group(1))
            pdf = ""
            for l in e.findall("a:link", _NS):
                if l.get("title") == "pdf":
                    pdf = l.get("href", "")
            published = _ws(e.findtext("a:published", namespaces=_NS))
            doi = clean_doi(e.findtext("ax:doi", namespaces=_NS))
            out.append(PaperRec(
                source=self.name, external_id=aid, arxiv_id=aid, doi=doi,
                title=_ws(e.findtext("a:title", namespaces=_NS)),
                authors=[_ws(a.findtext("a:name", namespaces=_NS)) for a in e.findall("a:author", _NS)],
                year=int(published[:4]) if published[:4].isdigit() else None,
                abstract=_ws(e.findtext("a:summary", namespaces=_NS)),
                url=f"https://arxiv.org/abs/{aid}", pdf_url=pdf or f"https://arxiv.org/pdf/{aid}",
                venue=_ws(e.findtext("ax:journal_ref", namespaces=_NS))))
        return out


class Crossref(Source):
    name = "crossref"

    def interval(self):
        t = TERMS["crossref"]
        return t["min_interval_polite"] if self.contact_email else t["min_interval"]

    def search(self, query, limit=20):
        params = {"query.bibliographic": query, "rows": limit,
                  "select": "DOI,title,author,issued,abstract,URL,is-referenced-by-count,container-title"}
        if self.contact_email:
            params["mailto"] = self.contact_email
        r = self.get("https://api.crossref.org/works", params)
        out = []
        for it in r.json().get("message", {}).get("items", []):
            titles = it.get("title") or []
            if not titles:
                continue
            abstract = re.sub(r"<[^>]+>", " ", it.get("abstract", "") or "")
            parts = (it.get("issued", {}).get("date-parts") or [[None]])[0]
            out.append(PaperRec(
                source=self.name, external_id=it.get("DOI", ""), doi=clean_doi(it.get("DOI")),
                title=_ws(titles[0]),
                authors=[_ws(f"{a.get('given', '')} {a.get('family', '')}") for a in it.get("author", [])],
                year=parts[0] if parts and isinstance(parts[0], int) else None,
                abstract=_ws(abstract), url=it.get("URL", ""),
                citations=it.get("is-referenced-by-count"),
                venue=_ws((it.get("container-title") or [""])[0])))
        return out


def _uninvert(idx: dict | None) -> str:
    if not idx:
        return ""
    words: list[tuple[int, str]] = []
    for w, positions in idx.items():
        words.extend((p, w) for p in positions)
    return " ".join(w for _, w in sorted(words))


class OpenAlex(Source):
    name = "openalex"

    def search(self, query, limit=20):
        if not self.api_key:
            raise SourceError("openalex: a free API key is required (add it under Sources).")
        r = self.get("https://api.openalex.org/works",
                     {"search": query, "per-page": min(limit, 50), "api_key": self.api_key,
                      "select": "id,doi,title,publication_year,authorships,abstract_inverted_index,"
                                "cited_by_count,primary_location,ids"})
        out = []
        for w in r.json().get("results", []):
            if not w.get("title"):
                continue
            loc = w.get("primary_location") or {}
            arx = ""
            m = re.search(r"arxiv\.org/abs/(.+)$", (w.get("ids") or {}).get("arxiv", "") or "")
            if m:
                arx = m.group(1)
            out.append(PaperRec(
                source=self.name, external_id=w.get("id", ""), doi=clean_doi(w.get("doi")), arxiv_id=arx,
                title=_ws(w["title"]),
                authors=[a.get("author", {}).get("display_name", "") for a in w.get("authorships", [])][:12],
                year=w.get("publication_year"), abstract=_uninvert(w.get("abstract_inverted_index")),
                url=w.get("doi") or loc.get("landing_page_url") or w.get("id", ""),
                pdf_url=loc.get("pdf_url") or "", citations=w.get("cited_by_count"),
                venue=_ws((loc.get("source") or {}).get("display_name"))))
        return out


class SemanticScholar(Source):
    name = "semanticscholar"

    def interval(self):
        return TERMS["semanticscholar"]["min_interval"]

    FIELDS = "title,abstract,year,authors,externalIds,citationCount,url,openAccessPdf,venue"
    GRAPH = "https://api.semanticscholar.org/graph/v1/paper"

    def _headers(self) -> dict:
        return {"x-api-key": self.api_key} if self.api_key else {}

    def search(self, query, limit=20):
        r = self.get(f"{self.GRAPH}/search",
                     {"query": query, "limit": min(limit, 100), "fields": self.FIELDS}, self._headers())
        return [rec for p in (r.json().get("data", []) or []) if (rec := self._rec(p))]

    def neighbours(self, ref: str, direction: str, limit: int = 20) -> list[PaperRec]:
        """Papers this one cites (direction="references") or papers citing it ("citations").
        `ref` is a Semantic Scholar paperId or a prefixed id such as DOI:10.x/y or ARXIV:2401.00001."""
        if direction not in ("references", "citations"):
            raise ValueError(direction)
        r = self.get(f"{self.GRAPH}/{quote(ref, safe=':/.')}/{direction}",
                     {"limit": max(1, min(limit, 100)), "fields": self.FIELDS}, self._headers())
        inner = "citedPaper" if direction == "references" else "citingPaper"
        return [rec for row in (r.json().get("data", []) or []) if (rec := self._rec((row or {}).get(inner) or {}))]

    def _rec(self, p: dict) -> PaperRec | None:
        if not p.get("title"):
            return None
        ext = p.get("externalIds") or {}
        return PaperRec(
            source=self.name, external_id=p.get("paperId", "") or "", doi=clean_doi(ext.get("DOI")),
            arxiv_id=ext.get("ArXiv", "") or "", title=_ws(p["title"]),
            authors=[a.get("name", "") for a in p.get("authors", []) or []][:12], year=p.get("year"),
            abstract=_ws(p.get("abstract")), url=p.get("url", "") or "",
            pdf_url=(p.get("openAccessPdf") or {}).get("url", "") or "", citations=p.get("citationCount"),
            venue=_ws(p.get("venue")))


SOURCES = {"arxiv": ArXiv, "crossref": Crossref, "openalex": OpenAlex,
           "semanticscholar": SemanticScholar}
# Enabled out of the box. OpenAlex joins automatically once the user adds a key.
DEFAULT_ENABLED = ["arxiv", "crossref", "semanticscholar"]
