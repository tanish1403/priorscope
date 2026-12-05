"""Scoring. Every number shown to users is computed here, never by the model.

Label weights (how strongly a verified paper anticipates a claim):
    anticipates=1.0  partial=0.5  related=0.15  unrelated=0  unsupported=0
A claim's overlap = max weight over papers whose quote verified.
Idea overlap = mean of claim overlaps (so one fully anticipated claim does not
condemn an idea that has other new parts, but is still shown prominently).

The report page repeats WEIGHTS, claim/idea overlap and verdict() in frontend/src/whatif.ts so a reader can hide
papers and see the overlap that remains; change both together.

Confidence is separate from overlap: it measures how much we can trust a
"nothing found" result and is built from five bounded components.
"""
from __future__ import annotations

from dataclasses import dataclass, field

WEIGHTS = {"anticipates": 1.0, "partial": 0.5, "related": 0.15, "unrelated": 0.0, "unsupported": 0.0}
LABELS = ("anticipates", "partial", "related", "unrelated")


@dataclass
class Coverage:
    papers_found: int = 0
    papers_judged: int = 0
    full_text_papers: int = 0
    sources_enabled: int = 0
    sources_ok: int = 0
    quotes_total: int = 0          # judgements that required a quote (anticipates/partial/related)
    quotes_verified: int = 0
    queries_run: int = 0
    judgements_reused: int = 0     # papers whose earlier judgement was reused (quotes re-verified)
    papers_from_expansion: int = 0  # found via references/citations of the closest papers (in papers_found)
    expansion_seeds: int = 0       # papers whose references and citations were followed
    expansion_papers_judged: int = 0


@dataclass
class Confidence:
    level: str
    score: float
    reasons: list[str] = field(default_factory=list)


def claim_overlap(labels_verified: list[str]) -> float:
    return max((WEIGHTS.get(l, 0.0) for l in labels_verified), default=0.0)


def idea_overlap(per_claim: dict[str, float]) -> float:
    return round(sum(per_claim.values()) / len(per_claim), 3) if per_claim else 0.0


def verdict(overlap: float, per_claim: dict[str, float], papers_judged: int) -> str:
    if papers_judged == 0:
        return "inconclusive"
    if any(v >= 1.0 for v in per_claim.values()) and overlap >= 0.5:
        return "likely_anticipated"
    if any(v >= 1.0 for v in per_claim.values()) or overlap >= 0.3:
        return "partly_anticipated"
    if any(v >= 0.5 for v in per_claim.values()):
        return "partial_overlap_found"
    return "no_anticipating_evidence_found"


_VERDICT_TEXT = {
    "inconclusive": "Inconclusive: no papers could be judged.",
    "no_anticipating_evidence_found": "No anticipating evidence found",
    "partial_overlap_found": "Partial overlap found with earlier work",
    "partly_anticipated": "Parts of this idea appear to be already published",
    "likely_anticipated": "This idea appears to be largely already published",
}


def statement(v: str, c: Coverage, sources: list[str], date: str) -> str:
    """The one-line headline. Deliberately never says an idea 'is novel'."""
    head = _VERDICT_TEXT[v]
    if v == "inconclusive":
        return head + f" ({c.papers_found} found, searched {', '.join(sources) or 'no sources'} on {date})."
    return (f"{head} in the {_n(c.papers_judged, 'paper')} judged ({c.papers_found} found) "
            f"across {', '.join(sources)}, searched on {date}. This is not proof of novelty.")


def _n(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def confidence(c: Coverage) -> Confidence:
    reasons: list[str] = []
    # 1. breadth: judged papers (saturates at 40)
    breadth = min(c.papers_judged / 40.0, 1.0)
    if c.papers_judged < 10:
        reasons.append(f"only {_n(c.papers_judged, 'paper')} {'was' if c.papers_judged == 1 else 'were'} judged")
    # 2. depth: share with full text
    depth = (c.full_text_papers / c.papers_judged) if c.papers_judged else 0.0
    abs_only = 100 - round(depth * 100)
    if c.papers_judged and abs_only >= 50:
        reasons.append(f"abstracts only for {abs_only}% of judged papers")
    # 3. source health
    health = (c.sources_ok / c.sources_enabled) if c.sources_enabled else 0.0
    if c.sources_enabled and c.sources_ok < c.sources_enabled:
        reasons.append(f"{c.sources_enabled - c.sources_ok} of {_n(c.sources_enabled, 'source')} failed")
    if c.sources_enabled <= 1:
        reasons.append("only one source searched")
    # 4. verification rate
    if c.quotes_total:
        vrate = c.quotes_verified / c.quotes_total
        if vrate < 0.8:
            reasons.append(f"{_n(c.quotes_total - c.quotes_verified, 'model quote')} failed verification")
    else:
        vrate = 1.0 if c.papers_judged else 0.0
    # 5. query breadth
    qb = min(c.queries_run / 8.0, 1.0)
    if c.queries_run < 4:
        reasons.append(f"only {_n(c.queries_run, 'query', 'queries')} {'was' if c.queries_run == 1 else 'were'} run")
    score = round(0.30 * breadth + 0.20 * depth + 0.20 * health + 0.15 * vrate + 0.15 * qb, 3)
    if c.papers_judged == 0 or c.sources_ok == 0:
        score = 0.0
    level = "high" if score >= 0.75 else "medium" if score >= 0.5 else "low"
    # a depth-poor run can never be rated high
    if level == "high" and depth < 0.25:
        level = "medium"
    return Confidence(level, score, reasons)
