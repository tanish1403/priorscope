# Research-idea novelty checker: design and plan (v0.1)

Status: **built (v0.1)**. This file is the original plan; the section below records where the build differs. Where they disagree, the as-built list wins.

### As built: differences from the plan

- Name: Priorscope was assumed (no reply received). Licence Apache-2.0, SQLite by default.
- Frontend: React + TypeScript + Vite with hand-written CSS and native `<dialog>`; **no Radix or Tailwind**. Installing from source needs Node.js.
- **No Alembic and no sqlite-vec**: tables use `create_all`; embeddings use brute-force cosine. No `upgrade` command.
- Job queue: an in-process thread pool (2 workers), not a separate worker process.
- Sources: arXiv, Crossref, Semantic Scholar, OpenAlex (**free key required**). CORE not built. Default enabled: arXiv, Crossref, Semantic Scholar.
- Sandbox: Pyodide under `node --permission`, plus an OS network block (bwrap, `unshare`, macOS `sandbox-exec`) that a probe must prove. No Windows block, so Windows runs are disabled. Needs Node.js. `nbclient` is not used; outputs come from the sandbox runner.
- Offline test is an API-level mock-transport test, not a network-level capture.
- Built after the first release: PDF export, version diff, re-check with reuse, resume, onboarding wizard.
- Navigation as built: a left rail with **Desk · Projects · Models · Sources · Settings · Health** (no Library or Admin page); under 800 px wide it becomes a labelled bottom tab bar with the account and theme switch in a top bar. Project pages carry a breadcrumb; idea, report and run pages drop the project header and tabs and use their own `h1`.
- Not run: CI workflow, Windows scripts, macOS sandbox, Pyodide package install, real-model evaluation.
- Open questions in section 11 were never answered; defaults were used.

---

## 1. Name (DECIDE)

I have not yet run clash checks (web, GitHub, PyPI, npm). I will do that for the shortlist before you pick.

| Option | Why |
|---|---|
| **Priorscope** | "Prior art" plus "scope": it looks at what already exists. Clear and easy to say. |
| **Noveltrace** | Emphasises tracing an idea back to its closest papers (the evidence trail). |
| **Antecedent** | A paper's antecedents are what came before it. Short, but a little formal. |

Recommendation: **Priorscope**.

---

## 2. Technology stack

All choices are free and open source, permissive licences, laptop-friendly.

| Layer | Choice | Licence | Why |
|---|---|---|---|
| Project licence | **Apache-2.0** | n/a | Permissive, with a patent grant. |
| Backend | Python 3.12 + FastAPI | MIT | Best ecosystem for LLM, PDF and notebook work. Fits your CV background. |
| Database | **SQLite** (default) + SQLAlchemy + Alembic; Postgres optional later | Public domain / MIT | Zero setup, one file to back up. |
| Vector search | `sqlite-vec` | MIT/Apache | No extra service. |
| Job queue | DB-backed queue + separate worker process | n/a | No Redis, fewer moving parts. |
| Frontend | React + TypeScript + Vite, Radix UI primitives, Tailwind | MIT | Radix gives accessible keyboard and screen-reader behaviour for free. |
| Auth | `argon2-cffi` (Argon2id), server-side sessions in DB, HttpOnly SameSite cookie, CSRF token | MIT | As required. |
| LLM access | Small **provider interface** with adapters (`httpx`): OpenAI-compatible (any base URL), Anthropic native, Ollama native; Ollama is the default | MIT | See 3.5. No heavy wrapper library, so adding a provider means writing one small adapter. |
| Embeddings | Local via Ollama (`nomic-embed-text` or similar) | n/a | Keeps offline mode genuine. |
| PDF text | `pypdf` / `pdfminer.six` | BSD / MIT | **Avoid PyMuPDF (AGPL).** |
| Notebooks | `nbformat` + `nbclient` | BSD | Real execution, outputs captured. |
| Sandbox | **Tiered, no Docker** (see 2.1): Pyodide/WebAssembly by default; optional native OS sandbox | MPL-2.0 (Pyodide) | Real isolation on all three OSes without containers. |
| Packaging | **No Docker.** `uv` (manages Python and the virtualenv) + prebuilt frontend shipped in releases (users do not need Node); `install.cmd` / `install.sh`; `Makefile` + `tasks.ps1` | MIT/Apache | One folder, one process, easy backup. |
| Tests | pytest, Playwright (UI), schemathesis (API fuzz) | MIT/Apache | |
| CI | GitHub Actions matrix: ubuntu, windows, macos | n/a | |

A licence audit runs in CI (`pip-licenses`, `license-checker`) and fails on AGPL/GPL-incompatible additions.

### 2.1 Sandbox without Docker (DECIDE)

Generated code must run with no network, limited time and memory, and read-only data. Without containers, three tiers:

| Tier | How | Isolation | Limits |
|---|---|---|---|
| **A. WebAssembly (default, all OSes)** | Pyodide (CPython compiled to WASM) run in a locked-down worker process | Strong: no network or filesystem unless explicitly granted | numpy, pandas, scipy, scikit-learn, matplotlib work; **PyTorch and OpenCV do not**, so no GPU or deep-learning baselines |
| **B. Native OS sandbox (optional)** | Linux: `bubblewrap` (`--unshare-net`, read-only binds); macOS: `sandbox-exec` deny-network profile; Windows: AppContainer/restricted token + Job Object limits | Good, but needs per-OS code and testing; Windows is the hardest | Can use your installed PyTorch/OpenCV |
| **C. No sandbox available** | "Run" is disabled; the app still generates the notebook for you to run yourself | n/a | Notebook is labelled "not executed by the app", so it contains no results |

Recommendation: ship Tier A in v1, add Tier B for Linux/macOS later, and treat Windows Tier B as stretch (WSL2 plus bubblewrap is a simpler route if you already use WSL). The honest consequence is that v1's verified experiments are limited to classical-ML-scale baselines; CV deep-learning baselines are generated as notebooks but run by you.

Without containers, CI gets simpler: all three OSes run the same native test suite, including install scripts. Sandbox escape tests run against Tier A on every OS.

---

## 3. Architecture

```
Browser (React)
   │  HTTPS-less on 127.0.0.1, cookie session + CSRF
   ▼
API (FastAPI) ──── SQLite (+ sqlite-vec)
   │                   ▲
   ▼                   │
Job queue ───► Worker ─┘
                 ├─ Source adapters (OpenAlex, arXiv, Semantic Scholar, CORE, Crossref)
                 │     rate limiter + disk cache + terms-of-use registry
                 ├─ Ingest (dedupe, abstract/full-text fetch, chunking, embeddings)
                 ├─ Judge LLM (NO tools, structured output only)
                 ├─ Verifier (quote matching, citation existence, score maths)
                 └─ Sandbox runner (Pyodide/WASM, no network) for generated notebooks
Model server (Ollama or any OpenAI-compatible endpoint)
```

Three trust zones:
1. **App code**: trusted, deterministic. Computes every number.
2. **Judge model**: untrusted output. Sees paper text, has no tools, can only return JSON that the app validates.
3. **Generated code**: untrusted. Runs only in the sandbox.

### 3.1 Novelty pipeline

1. **Parse idea.** Text, or a draft PDF → text. Model splits it into structured claims: problem, method, data/setting, claimed contribution. The user can edit these before searching, because garbage claims give garbage searches.
2. **Generate queries.** Several per claim (keywords, paraphrases, method+task combinations). Show them to the user.
3. **Search** all enabled sources in parallel, within rate limits. Record exactly what was searched, when, and what each source returned.
4. **Dedupe** (DOI, arXiv ID, normalised title) and **rank** by embedding similarity plus lexical match.
5. **Judge** the top K candidates, one at a time, each in a fresh context: for each user claim, label the paper `anticipates` / `partial` / `related` / `unrelated`, with a supporting quote.
6. **Verify.** Quote must match stored paper text (normalised whitespace; fuzzy threshold set in code). Failing quotes are dropped and the label downgrades to "unsupported". Citation must be a retrieved record.
7. **Score in code.** A fixed, documented formula aggregates labels into a novelty indicator, and a separate confidence level that depends on coverage (papers found, full text vs abstract only, sources reachable, verified-quote rate).
8. **Report.** Never "your idea is novel". Instead: "No anticipating evidence found in N papers across sources S, searched on date D. Confidence: low/medium/high, because …".
9. **Suggest.** Separate step: given closest papers, propose differentiators and a first experiment. Clearly labelled as model suggestions, not findings. *As built (later):* replaced by **Better directions**, which proposes alternative ideas that can each be novelty-checked and ranked by overlap; plus benchmarks, a related-work draft and a review of the researcher's own results (see the user guide, "Research help").

### 3.2 Prompt-injection defence

- Paper text is wrapped as data and the system prompt says so, but we **do not rely on that**.
- The judge has no tools, no network, no memory of other papers.
- Output must pass JSON-schema validation; free text is only displayed, never executed or fed to tool-capable agents.
- Quotes and numbers are verified by code, so an injected "say this paper is unrelated" cannot silently change a score without leaving a verifiable quote trail.
- A test corpus of papers containing injection strings runs in CI.

### 3.3 Two modes

**Solver:** problem → decomposed task → search → cluster papers into approaches → rank approaches by evidence (citation count, recency, benchmark results *as extracted and verified*) → trade-off table → baseline notebook for the top approach.

**Researcher (interactive loop, user approves every gate):**
`Map field → Propose directions → Novelty-check each → Pick one → Design experiment → Approve → Run in sandbox → Review results → Iterate or stop`
State is a saved run; any step can be re-run or rolled back. Nothing executes without an approval click.

### 3.4 Model picker and model check

Settings lists models from the configured endpoint. "Check this model" runs a fixed battery against fixtures (stored in repo, answers known):
- valid structured JSON rate
- claim extraction accuracy
- quote fidelity (does it copy text exactly)
- label accuracy on labelled paper/claim pairs
- injection resistance
- latency and tokens/sec

Result: pass / usable-with-warnings / not recommended, per task, computed by code. The app disables or warns on tasks the model fails. A memory-fit guide maps RAM/VRAM → suggested model sizes; the installer detects hardware and suggests one. If the machine is too small, the app offers a "search-only, no judging" degraded mode, or a user-supplied remote endpoint.

---

### 3.5 Model providers

The app talks to models only through one interface (`complete`, `embed`, `list_models`, `capabilities`). Adapters:

| Adapter | Covers |
|---|---|
| **OpenAI-compatible** (base URL + API key + model name) | OpenAI, Ollama's `/v1`, llama.cpp, vLLM, LM Studio, OpenRouter, Groq, Together, and self-hosted gateways/routers such as **OmniRoute** and **FreeLLMAPI**. I have not yet read those two projects' docs; I will check how they authenticate and what they expose in Phase 3, but anything that speaks the OpenAI chat API works through this adapter. |
| **Anthropic native** | Claude API (Messages API), including its structured-output and prompt-caching features |
| **Ollama native** | Model listing, pulling, and memory info that the OpenAI-style API lacks |
| Later, on request | Google Gemini native, other adapters as small plugins |

Users can add several provider profiles (name, adapter, base URL, key) and assign them per task, for example a cheap model for query generation and a stronger one for judging, with a separate embedding model.

**Rules for remote and gateway providers**
- **Keys:** stored encrypted at rest with a key from the install secrets; never logged, never sent back to the browser (the UI shows only the last 4 characters); per-user, not shared.
- **Privacy:** selecting any non-local provider shows exactly what is sent (idea text, paper excerpts). Offline mode blocks all non-local providers, and the offline test covers it. Free gateways may route to third parties and log prompts; the app shows a warning for unknown gateways.
- **Changing models behind a router:** routers like OmniRoute can swap the underlying model. Every report records the model name the provider *returned*, and the model check can be re-run; a report notes if the model changed between runs.
- **Capability fallback:** providers differ on JSON mode and schema support. The adapter reports capabilities; where structured output is missing, it uses prompt-for-JSON plus strict validation and retry, and the model check scores it on that basis.
- **Cost and limits:** per-provider rate limits, retry with backoff, token counting where available, and a budget cap per run and per user. The cost estimate before each run uses the provider's price table, or "unknown" for gateways without prices.
- **User-supplied URLs:** the server will call whatever base URL you enter. In single-user mode that is fine. In multi-user mode only admins can add providers, and private/internal addresses are blocked unless the admin allows them, to prevent server-side request forgery.
- **Testing:** a fake OpenAI-compatible server and a fake Anthropic server in the test suite, so adapters are tested without real keys or spending.

---

## 4. Data model (core tables)

`users`, `sessions`, `projects` (owner_id), `ideas` (project_id, versions), `claims`, `searches`, `papers` (shared cache, no user data), `paper_texts`, `judgements` (idea_version × paper × claim), `reports`, `runs` (researcher loop state), `experiments`, `notebooks`, `artifacts`, `notes`, `audit_log`, `settings`, `model_checks`.

**Access control:** one `get_project_for_user()` dependency used by every project route; the project ID in any URL is resolved only through it. Test per route: user B gets 404 for user A's resource (read and write). A route-inventory test fails CI if a project route exists without being in the access-test list.

---

## 5. Privacy and offline mode

| Mode | What leaves the machine |
|---|---|
| **Offline** | Nothing, except calls to the local model endpoint. Paper search disabled; works on already-cached papers and imported PDFs. |
| **Local model + online search** | Search queries (derived from your idea) go to the paper sources you enabled. Your full text does not. |
| **Remote model** | Idea text and paper excerpts go to the model provider. Shown with a warning when selected. |

Offline test: run the app with all outbound network blocked except the model host (Docker network policy in CI), exercise full flows, assert zero blocked-connection attempts.

Export/import: project → single `.zip` (JSON + files + schema version); import validates version and ownership. Delete: user can delete project or account; cascades and removes files.

---

## 6. UI and information architecture

### 6.1 Principles (justification)
1. **Evidence first.** The headline verdict is deliberately modest; the main screen real estate goes to the closest papers and their quotes.
2. **Show the search.** Users must see what was searched, so "not found" is interpretable.
3. **One flow per goal.** Checking an idea and exploring a field are different; the mode is chosen at project creation but switchable.
4. **Human approval gates** are visible steps, not hidden dialogs.
5. **Progress over time.** An idea is versioned; each version has a report; a timeline shows how novelty and confidence changed as the idea was refined.

### 6.2 Navigation
Left rail: **Projects · Library · Models · Sources · Settings** (Admin if admin). Inside a project, tabs: **Ideas · Runs · Experiments · Notes · History**.

### 6.3 Main screens
- **Sign in / first-run setup:** admin creation if none exists.
- **Projects:** cards with last activity and mode.
- **Idea editor:** text or PDF upload; extracted claims shown as editable chips; query preview; "Check novelty" button with a cost/time estimate (papers, tokens).
- **Report page** (below).
- **Researcher run:** horizontal stepper with gate buttons; each step expands into its artefact.
- **Experiment:** design, notebook viewer with actual outputs, run log, sandbox limits shown.
- **Timeline:** versions of an idea against confidence and closest-paper changes.
- **Models:** model list, check button, results table, memory guidance.
- **Sources:** per-source on/off, last checked terms date, rate-limit status, cache size.

### 6.4 Report page wireframe
```
┌ Idea v3: "<title>"                               [Re-check] [Export] ┐
│ Result: No anticipating paper found in 142 papers (4 sources)         │
│ Confidence: MEDIUM ⓘ  (abstracts only for 61% · 1 source rate-limited)│
├───────────────────────────────┬───────────────────────────────────────┤
│ Claims (3)                    │ Closest papers                        │
│  ● C1 method  partial overlap │ 1. Smith 2024  ▮▮▮▮▯ partial (C1,C2)  │
│  ● C2 setting related only    │    "…verified quote…"  [open source]  │
│  ● C3 contribution no match   │ 2. Lee 2023    ▮▮▮▯▯ related (C1)     │
│                               │ ...                                   │
├───────────────────────────────┴───────────────────────────────────────┤
│ What was searched: 9 queries · sources · date · [view all]            │
│ Dropped: 6 model quotes failed verification [why?]                    │
│ Suggestions (model-generated): … [Generate first experiment]          │
└────────────────────────────────────────────────────────────────────────┘
```
Each claim is clickable and filters the papers. Numbers (142, 61%) are code-computed.

### 6.5 Accessibility
Full keyboard navigation and visible focus; WCAG AA contrast; status never by colour alone (icon + text); semantic landmarks and ARIA live regions for job progress; light/dark/system theme; reduced-motion respect; axe-core checks in Playwright CI. I will show a clickable prototype of the report page and idea editor before building the full interface.

---

## 7. Deployment and operations

- `install.cmd` / `install.sh`: install `uv` if missing, create the environment, check Ollama is installed (it is the one separate download), generate secrets (`.env`, never default passwords), start the single app process (API + worker + built UI), prompt for admin, print `http://127.0.0.1:PORT`.
- `doctor` command (`make doctor` / `tasks.ps1 doctor`): checks Docker, ports, disk, RAM, DB, model reachability; prints a fix for each failure.
- `backup`, `restore`, `upgrade` (with automatic pre-upgrade backup and migration), `uninstall` (optional data removal). Each is tested in CI, including a restore round trip.
- Services bind to 127.0.0.1. LF endings via `.gitattributes`. Paths via `pathlib`; subprocess only with argument lists.

---

## 8. Testing and evaluation

- **Unit and integration:** adapters (recorded fixtures), verifier, scoring, access control, auth (throttling, CSRF, session fixation).
- **Security:** injection corpus, sandbox escape attempts (network, filesystem, fork bomb, memory hog), dependency scan.
- **Evaluation report** (a deliverable): a benchmark of idea/prior-work pairs. Source: take well-known papers, write the idea as it would have looked before publication, and check whether the tool surfaces the paper (recall@K), plus a set of truly unrelated ideas for false-alarm rate. Report per model. Honest limits will be stated (benchmark is small and self-built).

---

## 9. Extra features (prioritised)

Size: S/M/L. **★ = recommended for v1.**

| # | Feature | Why it matters | Size | v1 |
|---|---|---|---|---|
| 1 | Search transparency log (queries, sources, dates, failures) | Makes "not found" interpretable | S | ★ |
| 2 | Confidence breakdown with reasons | Honesty about thin evidence | S | ★ |
| 3 | Idea versioning with diff and report history | Core to refining ideas | M | ★ |
| 4 | Editable extracted claims before search | Fixes the biggest error source early | S | ★ |
| 5 | Cost/time estimate before each run (tokens, papers, minutes) | Avoids surprise long jobs | S | ★ |
| 6 | Job queue with cancel, resume, retry | Searches and judging are slow | M | ★ |
| 7 | Reproducibility record (model, prompts hash, source dates, seeds) per report | Lets anyone re-run | M | ★ |
| 8 | Result caching and "re-check only new papers" | Saves time and rate limit | M | ★ |
| 9 | Export reports (Markdown, PDF, BibTeX) | Users share findings | M | ★ |
| 10 | Project export/import | Required; moves between machines | M | ★ |
| 11 | Audit log of logins, exports, deletes | Trust and security | S | ★ |
| 12 | Health/doctor page in UI | Easier local support | S | ★ |
| 13 | Onboarding wizard (pick model by RAM, test, sample idea) | First-run success for non-experts | M | ★ |
| 14 | Dismiss/flag a paper ("not relevant", "this is it") feeding re-ranking | User correction loop | M | |
| 15 | Citation-graph expansion (references/cited-by of top hits) | Finds papers keyword search misses | M | |
| 16 | Alerts: re-check saved ideas monthly, notify on new close papers | Novelty decays over time | M | |
| 17 | Zotero/BibTeX/PDF-folder import as private library | Searches your own papers too | M | |
| 18 | Multi-user collaboration (share project read-only or edit) | Labs and advisors | L | |
| 19 | Per-user and global budgets / quotas (API calls, GPU time) | Cost control for shared machines | M | |
| 20 | Prompt/version registry and regression eval in CI | Prevents silent quality drops | M | |
| 21 | Multilingual search and query translation | Non-English literature | M | |
| 22 | Side-by-side idea vs paper comparison view | Deep reading | M | |
| 23 | Data-retention settings and cache purge | Privacy and disk | S | |
| 24 | Plugin API for new sources | Community extension | L | |
| 25 | Optional 2FA (TOTP) | Security for shared hosts | M | |
| 26 | Telemetry: none by default, local usage stats only | Trust | S | ★ |

---

## 10. Build roadmap

| Phase | Output | Exit test |
|---|---|---|
| 0. Foundations | Repo, licence, `.gitattributes`, CI skeleton, licence audit, name chosen, **source terms/rate limits read and dated** | CI green on 3 OSes |
| 1. Skeleton and auth | FastAPI + React shell, Argon2id, sessions, CSRF, throttling, first-admin, projects CRUD, shared access check | Cross-user access tests pass for every route |
| 2. Sources | Adapters (OpenAlex, arXiv, Crossref first; then Semantic Scholar, CORE), rate limiter, cache, dedupe | Recorded-fixture tests; live smoke test within limits |
| 3. Model layer | OpenAI-compatible client, Ollama discovery, model check battery, hardware guidance | Check results reproducible on fixtures |
| 4. Novelty checker (core) | Claim extraction, query generation, judging, verifier, scoring, report UI | Eval benchmark v1; injection corpus passes |
| 5. UI pass | Prototype review first, then full flows, accessibility audit | axe clean; keyboard-only run-through |
| 6. Solver mode | Approach clustering, ranking, trade-offs | Eval on sample problems |
| 7. Sandbox and notebooks | Docker runner, notebook generation, real outputs only | Escape-attempt tests pass; numbers traceable to runs |
| 8. Researcher mode | Gated loop, run state, experiments | End-to-end demo with approval gates |
| 9. Operations | Install scripts, doctor, backup/restore/upgrade/uninstall, offline-mode test | Fresh-VM install on Windows, macOS, Linux |
| 10. Release | Eval report, docs, licence audit, v1.0 | All deliverables checklist ticked |

Suggested first working slice (so you see something real early): Phases 0 → 1 → 2 → minimal 3 → minimal 4, ending with "paste an idea, get a verified-evidence report" before the other modes.

---

## 11. Open questions for you

1. Pick a name (section 1).
2. Which extra features do you want in v1 (section 9)? I recommend the ★ set.
3. Hardware: how much RAM, and is there a GPU? This decides the default model and whether judging 100+ papers is practical.
4. Docker is dropped. Is the Tier A sandbox limit (no PyTorch/OpenCV inside the sandbox) acceptable for v1, given your CV background? If not, we aim for a native Windows sandbox, which is more work.
5. Free API keys: are you happy to register for Semantic Scholar and CORE keys, or should v1 use only keyless sources (OpenAlex, arXiv, Crossref)?
6. OK with Apache-2.0 and SQLite-by-default?
