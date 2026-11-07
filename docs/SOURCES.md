# Sources and terms

Terms were last checked on **2026-11-04**. They change; re-read them before heavy use. The registry is `backend/priorscope/sources/base.py` (`TERMS`).

| Source | Key | Notes |
|---|---|---|
| arXiv | none | Atom API, polite rate limit; full text fetched as PDF only for the top papers |
| Crossref | none | Send a contact email in Settings to use the polite pool |
| Semantic Scholar | optional | Works without a key at low rate; a free key raises limits |
| OpenAlex | **required** | Free key; off until you add one |
| CORE | not implemented | Mentioned in the original plan, not built |

Each source has its own rate limiter and a 7-day cache. Paper text is treated as untrusted input throughout. Only the idea-derived search queries leave your machine. If a source fails, the report says so and confidence drops.
