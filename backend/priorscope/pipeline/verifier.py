"""Deterministic verification of model output against retrieved text.

The model never gets to assert a quote: we only keep it if it is found in the
stored paper text (abstract or full text). Matching is whitespace/case/quote
normalised, with a fuzzy fallback whose threshold is fixed here in code.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from rapidfuzz import fuzz

FUZZY_THRESHOLD = 92.0  # partial-ratio percent; fixed and documented
MIN_QUOTE_CHARS = 20
MAX_QUOTE_CHARS = 600

_QUOTES = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
           " ": " ", "−": "-"}


def normalise(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    for a, b in _QUOTES.items():
        s = s.replace(a, b)
    s = re.sub(r"-\s*\n\s*", "", s)          # de-hyphenate line breaks from PDFs
    s = re.sub(r"\s+", " ", s)
    return s.strip().lower()


@dataclass
class QuoteCheck:
    verified: bool
    score: float
    basis: str  # "abstract" | "full_text" | ""


def check_quote(quote: str, abstract: str, full_text: str = "") -> QuoteCheck:
    q = normalise(quote or "")
    q = q.strip(" .…\"'")
    # Small models often shorten a long passage with "..." in the middle. Each piece must then be
    # found on its own, in the same text and in order; pieces shorter than the minimum do not count.
    pieces = [x.strip(" .…\"'") for x in re.split(r"\s*(?:\.\.\.|…|\[\.\.\.\])\s*", q)]
    if len(pieces) > 1:
        return _check_pieces([x for x in pieces if x], abstract, full_text)
    if len(q) < MIN_QUOTE_CHARS or len(q) > MAX_QUOTE_CHARS:
        return QuoteCheck(False, 0.0, "")
    best = QuoteCheck(False, 0.0, "")
    for basis, text in (("abstract", abstract), ("full_text", full_text)):
        if not text:
            continue
        t = normalise(text)
        if q in t:
            return QuoteCheck(True, 100.0, basis)
        if len(t) >= len(q):
            score = float(fuzz.partial_ratio(q, t))
            if score > best.score:
                best = QuoteCheck(score >= FUZZY_THRESHOLD, score, basis if score >= FUZZY_THRESHOLD else "")
    if not best.verified:
        best.basis = ""
    return best


def _check_pieces(pieces: list[str], abstract: str, full_text: str) -> QuoteCheck:
    if sum(len(x) for x in pieces) < MIN_QUOTE_CHARS or any(len(x) < 12 for x in pieces):
        return QuoteCheck(False, 0.0, "")
    for basis, text in (("abstract", abstract), ("full_text", full_text)):
        if not text:
            continue
        t, pos = normalise(text), 0
        for x in pieces:
            i = t.find(x, pos)
            if i < 0:
                break
            pos = i + len(x)
        else:
            return QuoteCheck(True, 100.0, basis)
    return QuoteCheck(False, 0.0, "")


def citation_exists(paper_key: str, retrieved_keys: set[str]) -> bool:
    return paper_key in retrieved_keys
