"""Source adapter base: records, rate limiter, DB cache, terms registry."""
from __future__ import annotations

import hashlib
import re
import threading
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from typing import Callable

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import SourceCache, now

CACHE_TTL = timedelta(days=7)

# Terms and limits as read from each provider's own pages on TERMS_CHECKED.
# Re-check these before relying on them; providers change them (OpenAlex did in 2026).
TERMS_CHECKED = "2026-11-04"
TERMS = {
    "arxiv": {
        "min_interval": 3.0, "needs_key": False,
        "summary": "No more than 1 request per 3 seconds, single connection, across all your machines. "
                   "Metadata is CC0. Do not re-serve e-prints.",
        "url": "https://info.arxiv.org/help/api/tou.html",
    },
    "crossref": {
        "min_interval": 1.0, "min_interval_polite": 0.34, "needs_key": False,
        "summary": "Public pool: list requests 1/s, 1 concurrent. With a contact email (mailto): 3/s, "
                   "3 concurrent. The email is used only so Crossref can contact you.",
        "url": "https://www.crossref.org/blog/announcing-changes-to-rest-api-rate-limits/",
    },
    "openalex": {
        "min_interval": 0.5, "needs_key": True,
        "summary": "A free API key is required since 13 Feb 2026 (no more mailto/polite pool). "
                   "Credit-based: 100,000 credits/day with a key; a list/search request costs 10 credits. "
                   "Without a key only 100 test credits. Credit costs were described as not final.",
        "url": "https://groups.google.com/g/openalex-users/c/rI1GIAySpVQ",
    },
    "semanticscholar": {
        "min_interval": 1.1, "needs_key": False,
        "summary": "Unauthenticated requests share a global pool and may be throttled at busy times. "
                   "An API key gives 1 request/second. Keep the key private.",
        "url": "https://www.semanticscholar.org/product/api",
    },
}


@dataclass
class PaperRec:
    source: str
    title: str
    external_id: str = ""
    doi: str = ""
    arxiv_id: str = ""
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    abstract: str = ""
    url: str = ""
    pdf_url: str = ""
    citations: int | None = None
    venue: str = ""

    def key(self) -> str:
        if self.doi:
            return "doi:" + self.doi.lower()
        if self.arxiv_id:
            return "arxiv:" + re.sub(r"v\d+$", "", self.arxiv_id.lower())
        return "title:" + norm_title(self.title)

    def to_dict(self) -> dict:
        return asdict(self)


def norm_title(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()[:250]


def clean_doi(d: str | None) -> str:
    if not d:
        return ""
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", d.strip(), flags=re.I).lower()


class SourceError(Exception):
    pass


class RateLimiter:
    """Minimum spacing between calls, shared by every thread using the same source."""

    def __init__(self, min_interval: float, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.min_interval = min_interval
        self._clock, self._sleep = clock, sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:  # lock held while sleeping: enforces a single connection at a time
            t = self._clock()
            if t < self._next:
                self._sleep(self._next - t)
                t = self._next
            self._next = t + self.min_interval


_limiters: dict[str, RateLimiter] = {}
_limiters_lock = threading.Lock()


def limiter_for(name: str, interval: float) -> RateLimiter:
    with _limiters_lock:
        lim = _limiters.get(name)
        if lim is None or lim.min_interval != interval:
            lim = _limiters[name] = RateLimiter(interval)
        return lim


class Source:
    name = "base"

    def __init__(self, *, api_key: str = "", contact_email: str = "",
                 transport: httpx.BaseTransport | None = None,
                 limiter: RateLimiter | None = None):
        self.api_key = api_key
        self.contact_email = contact_email
        self.client = httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0), transport=transport,
                                   headers={"User-Agent": "Priorscope/0.1 (local research tool)"},
                                   follow_redirects=True)
        self.limiter = limiter or limiter_for(self.name, self.interval())

    def interval(self) -> float:
        return TERMS[self.name]["min_interval"]

    def get(self, url: str, params: dict | None = None, headers: dict | None = None) -> httpx.Response:
        for attempt in range(3):
            self.limiter.wait()
            try:
                r = self.client.get(url, params=params, headers=headers)
            except httpx.HTTPError as e:
                if attempt == 2:
                    raise SourceError(f"{self.name}: connection failed ({type(e).__name__})") from None
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code in (429, 503):
                if attempt == 2:
                    raise SourceError(f"{self.name}: rate limited (HTTP {r.status_code})")
                try:
                    wait = min(float(r.headers.get("Retry-After", "")), 30.0)
                except ValueError:
                    wait = 3.0 * (attempt + 1)
                time.sleep(wait)
                continue
            if r.status_code >= 400:
                raise SourceError(f"{self.name}: HTTP {r.status_code}")
            return r
        raise SourceError(f"{self.name}: failed")

    def search(self, query: str, limit: int = 20) -> list[PaperRec]:  # pragma: no cover
        raise NotImplementedError


def cache_key(source: str, query: str, limit: int) -> str:
    return hashlib.sha256(f"{source}|{limit}|{query.strip().lower()}".encode()).hexdigest()


def cached_search(db: Session, src: Source, query: str, limit: int) -> tuple[list[PaperRec], bool]:
    """Returns (records, from_cache). Cache is shared (no user data inside)."""
    return _cached(db, cache_key(src.name, query, limit), lambda: src.search(query, limit))


def cached_neighbours(db: Session, src: Source, ref: str, direction: str, limit: int) -> tuple[list[PaperRec], bool]:
    """References or citations of one paper, through the same 7-day cache as searches.
    The cache key is namespaced so it can never collide with a keyword query."""
    k = cache_key(src.name, f"\x00{direction}\x00{ref}", limit)
    return _cached(db, k, lambda: src.neighbours(ref, direction, limit))


def _cached(db: Session, k: str, fetch: Callable[[], list[PaperRec]]) -> tuple[list[PaperRec], bool]:
    row = db.scalar(select(SourceCache).where(SourceCache.key == k))
    if row and now() - row.at < CACHE_TTL:
        return [PaperRec(**d) for d in row.payload], True
    recs = fetch()
    payload = [r.to_dict() for r in recs]
    try:
        if row:
            row.payload, row.at = payload, now()
        else:
            db.add(SourceCache(key=k, payload=payload))
        db.commit()
    except IntegrityError:  # another job cached the same query a moment ago; theirs is as good as ours
        db.rollback()
    return recs, False
