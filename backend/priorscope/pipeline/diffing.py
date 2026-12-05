"""Word-level diff between two idea versions, computed by code (difflib)."""
from __future__ import annotations

import difflib
import re

MAX_TOKENS = 12000


def word_diff(a: str, b: str) -> dict:
    ta, tb = re.findall(r"\s+|\S+", a), re.findall(r"\s+|\S+", b)
    if len(ta) > MAX_TOKENS or len(tb) > MAX_TOKENS:
        raise ValueError("Text too long to compare.")
    ops: list[dict] = []
    added = removed = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ta, tb, autojunk=False).get_opcodes():
        if tag == "equal":
            ops.append({"op": "equal", "text": "".join(ta[i1:i2])})
            continue
        if i2 > i1:
            seg = "".join(ta[i1:i2])
            removed += len(seg.split())
            ops.append({"op": "delete", "text": seg})
        if j2 > j1:
            seg = "".join(tb[j1:j2])
            added += len(seg.split())
            ops.append({"op": "insert", "text": seg})
    return {"ops": ops, "words_added": added, "words_removed": removed, "identical": a == b}


def claim_diff(a: list[dict], b: list[dict]) -> dict:
    norm = lambda c: " ".join(c["text"].lower().split())
    sa, sb = {norm(c): c for c in a}, {norm(c): c for c in b}
    return {"added": [sb[k] for k in sb if k not in sa],
            "removed": [sa[k] for k in sa if k not in sb],
            "kept": [sb[k] for k in sb if k in sa]}
