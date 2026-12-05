# Sources and terms

Terms were last checked on **2026-11-04**. They change; re-read them before heavy use. The registry is `backend/priorscope/sources/base.py` (`TERMS`).

| Source | Key | Notes |
|---|---|---|
| arXiv | none | Atom API, polite rate limit; full text fetched as PDF only for the top papers |
| Crossref | none | Send a contact email in Settings to use the polite pool |
| Semantic Scholar | optional | Works without a key at low rate; a free key raises limits |
| OpenAlex | **required** | Free key; off until you add one |
| CORE | not implemented | Mentioned in the original plan, not built |

Each source has its own rate limiter and a 7-day cache. Paper text is treated as untrusted input throughout. Only the idea-derived search queries leave your machine (plus, for citation expansion below, the ids of papers already found). If a source fails, the report says so and confidence drops.

## Citation expansion (Semantic Scholar Graph API)

Keyword search misses earlier work that uses different words for the same thing. So after the first ranking, a check takes the **3 closest papers** that Semantic Scholar can identify (by its own paper id, a DOI, or an arXiv id) and asks the Graph API for the papers they cite and the papers citing them:

- `GET https://api.semanticscholar.org/graph/v1/paper/{id}/references`
- `GET https://api.semanticscholar.org/graph/v1/paper/{id}/citations`

Each seed contributes at most **20 new papers** (references and citations taken in turn). Papers already in the pool are merged by paper key (DOI, then arXiv id, then normalised title), so nothing is counted twice. The new papers are then ranked together with the keyword results and judged the same way: no paper gets in just because it was cited.

- The requests use Semantic Scholar's rate limiter and the same 7-day cache as searches (6 requests per check at most with the defaults, about 7 seconds without a key).
- It runs only when Semantic Scholar is enabled under Sources and answered the keyword search. It never runs in offline mode.
- Only paper ids leave your machine for these requests, never idea text.
- It can be turned off per check (the checkbox on the idea page, or `expand_seeds: 0` in `POST .../check`; `expand_per_seed` sets the per-seed cap, 1 to 50).
- The report's **What was searched** section, the Markdown and PDF exports, and the reproducibility record (`citation_expansion`, and `expand_seeds` / `expand_per_seed` in `config`) say how many papers came from expansion and how many of them were judged. Each request is in the full search log as `references of <paper key>` or `citations of <paper key>`. Papers found this way are marked "found by following citations".
