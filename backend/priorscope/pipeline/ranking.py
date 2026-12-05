"""Candidate ranking: lexical overlap (always) plus embedding similarity (when available)."""
from __future__ import annotations

import math
import re
from collections import Counter

_STOP = set("a an and are as at be by for from has have in into is it its of on or that the their this "
            "to using use used via we with without can our new based approach method paper study".split())


def tokens(s: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9][a-z0-9\-]+", s.lower()) if t not in _STOP and len(t) > 2]


def lexical_scores(query: str, docs: list[str]) -> list[float]:
    """TF-IDF-weighted share of query terms found in each doc, in [0, 1]."""
    q = Counter(tokens(query))
    if not q or not docs:
        return [0.0] * len(docs)
    dtoks = [set(tokens(d)) for d in docs]
    n = len(docs)
    idf = {t: math.log((n + 1) / (1 + sum(t in d for d in dtoks))) + 1 for t in q}
    total = sum(idf[t] * c for t, c in q.items())
    return [round(sum(idf[t] * c for t, c in q.items() if t in d) / total, 4) for d in dtoks]


def cosine(a: list[float], b: list[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


def combine(lex: list[float], emb: list[float] | None) -> list[float]:
    if emb is None:
        return lex
    lo, hi = (min(emb), max(emb)) if emb else (0, 1)
    span = (hi - lo) or 1.0
    return [0.5 * l + 0.5 * ((e - lo) / span) for l, e in zip(lex, emb)]
