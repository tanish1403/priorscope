# Architecture (as built)

```
Browser (React + TypeScript, Vite build served as static files)
   │  JSON over HTTP, session cookie + CSRF header
FastAPI app (one process, 127.0.0.1)
   ├─ api/        routers: auth, providers, settings, projects, reports, modes, advice, services
   ├─ security    Argon2id, sessions, CSRF, throttling, Fernet for API keys, SSRF guard
   ├─ pipeline/   novelty check: claims → queries → search → rank → judge → verify → score;
   │              advice.py: directions, benchmarks, related work, results review (checks in code)
   ├─ sources/    arXiv, Crossref, Semantic Scholar, OpenAlex; rate limiter + 7-day cache
   ├─ llm/        provider adapters (OpenAI-compatible, Ollama, Anthropic), JSON-schema retries, model check
   ├─ modes/      solver / researcher state machines, notebook builder, number guard
   ├─ sandbox/    Node + Pyodide runner behind an OS network block
   └─ SQLite (WAL) via SQLAlchemy; job runner = thread pool (2 workers)
```

## Trust boundaries

| Input | Treated as |
|---|---|
| Paper text, PDFs | untrusted; wrapped and neutralised; the judge has no tools; output schema-validated; quotes verified |
| Model output | untrusted; numbers come from code; unverified quotes dropped |
| Research help (advice.py) | paper references must be papers in the report; benchmark quotes must be in the paper text and contain the value; comparisons need both numbers found; other numbers are flagged. Its prompts are not in the report's prompts hash, so they do not block re-check reuse |
| The researcher's results text | untrusted data for the model (wrapped, never instructions); numbers read by code |
| Generated code | hostile; runs only in the sandbox with no network, time and memory limits, read-only data |
| Other users' projects | inaccessible; one shared access check returns 404 |

## Scoring (all in `pipeline/scoring.py`)

- Label weights: anticipates 1.0, partial 0.5, related 0.15, unrelated 0.
- Claim overlap = max weight over papers with a verified quote. Idea overlap = mean over claims.
- Verdict thresholds are fixed in code. Confidence = 0.30 breadth + 0.20 depth + 0.20 source health + 0.15 verification rate + 0.15 query breadth; never "high" when full-text depth is under 0.25.

## Quote verification (`pipeline/verifier.py`)

A quote is accepted if it matches the stored paper text after normalisation, or fuzzy-matches with partial ratio ≥ 92. Otherwise it is dropped and counted.

## Provider layer (`llm/`)

`presets.py` is the catalogue (also served to the UI and used to generate `docs/PROVIDERS.md`). `adapters.py` implements `openai`, `ollama` and `anthropic` over httpx. Requests retry on 429/502/503/504 with `Retry-After`, adapt to rejected parameters (and remember), strip `<think>` blocks, and give plain-language error hints. `db.ensure_columns()` adds new nullable columns to an older database file at startup; other schema changes still need a backup and restore.

## Reuse and resume (`pipeline/novelty.py`)

`reusable_judgements()` returns earlier judgements only if the earlier report is in the same project, for the same idea version, with identical claim texts, the same prompts hash and the same model (adapter and configured name). Papers whose earlier label was dropped as unsupported are excluded. Reused quotes pass through the normal verifier. Each run saves its prompts hash, model and claims into the report row early, so a crashed run can be a resume source.

## Code layout

`backend/priorscope/` (app), `backend/tests/` (tests), `frontend/src/` (UI), `scripts/` (smoke, UI e2e, licence audit, evaluation), `eval/` (benchmark), `docs/`.

## Adding things

- **A paper source:** subclass `Source` in `sources/adapters.py`, add its entry to `TERMS` with the date you read its terms, register it.
- **A model provider:** implement the small `Provider` protocol in `llm/adapters.py` and add it to `build_provider`.
- **A route that touches a project:** take the `Proj` dependency and add the route to the access test list; the inventory test fails otherwise.
