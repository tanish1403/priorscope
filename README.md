# Priorscope

> **Local-first research-idea novelty checker with verified evidence.**

Priorscope helps researchers investigate whether an idea appears to overlap with
existing literature. Paste an idea, upload a draft PDF, or explore a topic:
Priorscope searches configured paper sources, ranks the results, asks a
configured language model to compare the closest papers with the idea's claims,
and produces a report with the supporting papers and quotes.

Priorscope is deliberately evidence-oriented:

- model-generated quotes are checked against the paper text before they are shown;
- report numbers and scores are computed by application code, not by the model;
- every report records its model, prompts hash, sources, settings, and date;
- the application never claims to prove that an idea is novel.

> **Important:** “No anticipating evidence found” means that no anticipating
> evidence was found in the papers searched and judged for that run. It is not
> proof of novelty or freedom to operate. Read the cited papers yourself.

Priorscope is free and open source under the [Apache-2.0 license](LICENSE).
It is local-first, binds to `127.0.0.1` by default, stores application data in
one SQLite database, and does not require Docker.

## What it can do

- **Check an idea:** turn an idea or draft PDF into editable claims, search
  multiple sources, judge paper overlap, verify quotes, score coverage, and
  export a report.
- **Reuse and resume work:** re-check only new papers when the idea version,
  claims, prompts, and model are unchanged; resume interrupted jobs without
  repeating eligible judgements.
- **Find papers:** search enabled sources, deduplicate and rank results, filter
  by year or venue, and export BibTeX, RIS, CSL-JSON, or a reference list.
- **Explore research:** use Solver and Researcher modes with approval gates,
  generated baseline notebooks, and optional experiment pipelines.
- **Manage evidence:** compare idea versions, merge ideas, view claim-to-paper
  maps, identify papers to cite, and export Markdown, PDF, or an offline HTML
  report.
- **Run local or remote models:** Ollama, OpenAI-compatible servers, Anthropic,
  and the provider catalogue exposed in the Models page. API keys are encrypted
  at rest.
- **Work with privacy controls:** offline mode, local-model/online-search mode,
  or a remote-model mode with clear data-boundary implications.

## How Priorscope works

```mermaid
flowchart TD
    U[Researcher in browser] --> UI[React + TypeScript UI]
    UI --> API[FastAPI application]
    API --> AUTH[Session auth + CSRF + ownership checks]
    API --> DB[(SQLite database)]
    API --> JOB[Background job pool]

    JOB --> CLAIMS[Extract or edit claims]
    CLAIMS --> QUERIES[Generate search queries]
    QUERIES --> SOURCES[Paper source adapters]
    SOURCES --> CACHE[Rate limiting + 7-day search cache]
    CACHE --> DEDUPE[Deduplicate and rank papers]
    DEDUPE --> TEXT[Abstracts and optional full text]
    TEXT --> JUDGE[Configured LLM judges claim overlap]
    JUDGE --> VERIFY[Verify quotes against stored text]
    VERIFY --> SCORE[Code-computed overlap + confidence]
    SCORE --> REPORT[Report, reproducibility record, exports]
    REPORT --> DB

    API --> PROVIDERS[LLM provider adapters]
    PROVIDERS --> LOCAL[Local model server]
    PROVIDERS --> REMOTE[Remote API or gateway]

    MODES[Solver / Researcher modes] --> API
    MODES --> NOTEBOOK[Notebook builder]
    NOTEBOOK --> SANDBOX[Node + Pyodide sandbox]
    SANDBOX --> RESULTS[Verified experiment outputs]
    RESULTS --> REPORT
```

### Trust boundaries

| Boundary | Treatment |
| --- | --- |
| Browser and API | Same-origin requests, session cookies, CSRF protection, security headers, and trusted-host checks |
| User and project data | Project routes use one shared ownership dependency; foreign and unknown projects both return `404` |
| Paper text and PDFs | Treated as untrusted input and neutralised before judging |
| Model output | Schema-validated; unsupported or unverified quotes are dropped |
| Numeric results | Computed by deterministic application code; model prose cannot supply report numbers |
| Generated experiment code | Runs only through the sandbox when the platform provides an OS network block and resource controls |
| Provider URLs | Guarded against unsafe access; private URLs are disabled by default in multi-user mode |

## Quick start

### Requirements

| Requirement | Purpose |
| --- | --- |
| Python 3.11+ | Runs the backend; `uv` can install/manage it |
| `uv` | Creates the environment and installs the CLI |
| Node.js 20+ | Builds the web UI once and supports the experiment sandbox |
| A language model | Required for claim extraction and paper judging |
| About 1 GB disk and 6 GB+ RAM | Practical baseline; see [model guidance](docs/MODELS.md) |

### Linux or macOS

```bash
unzip priorscope.zip
cd priorscope
./install.sh
```

Open a new terminal after installation and start the application:

```bash
priorscope serve
```

The browser opens at <http://127.0.0.1:8765>. Stop the server with `Ctrl+C`.

### Windows 10/11

Install Node.js first, then open a new PowerShell window:

```powershell
winget install OpenJS.NodeJS.LTS
```

Right-click the downloaded ZIP, choose **Properties**, select **Unblock** if
available, extract it, and run:

```powershell
.\install.cmd
```

Open a new terminal after installation and start the application:

```powershell
priorscope serve
```

You can also double-click `start.cmd`. For Windows-specific details, including
PowerShell execution-policy behavior, see [docs/SETUP.md](docs/SETUP.md).

### Add a model

Ollama is the simplest local option:

```bash
# Install Ollama using the instructions at https://ollama.com
ollama pull qwen2.5:7b
```

Then open **Models**, add an Ollama provider at
`http://127.0.0.1:11434`, select the model, run **Check model**, and set it as
the default. Smaller models such as `qwen2.5:3b` may be better on machines with
less memory. See [docs/MODELS.md](docs/MODELS.md) and
[docs/PROVIDERS.md](docs/PROVIDERS.md) for alternatives.

### Verify the installation

```bash
priorscope doctor
```

The diagnostic reports required failures and optional warnings separately.
Missing Ollama or an unavailable experiment sandbox is not necessarily an
installation failure.

## First workflow

1. Open **Projects** and create a project.
2. Add an idea by pasting text or uploading a draft PDF.
3. Review, edit, add, or remove the extracted claims.
4. Use **Estimate** to preview papers, model calls, and approximate duration.
5. Run the check. Priorscope searches enabled sources, deduplicates and ranks
   papers, optionally fetches top-paper full text, judges claims, verifies
   quotes, and computes the result.
6. Read the report's verdict, confidence reasons, closest papers, quotes, and
   reproducibility record.
7. Open the source papers yourself before deciding how to revise the idea or
   cite a paper.
8. Export Markdown, BibTeX, or PDF. Use **Suggest** for evidence-grounded
   differentiation ideas.

The [user guide](docs/USER_GUIDE.md) covers version comparison, re-checking,
resuming, pipelines, Solver and Researcher modes, notebooks, privacy modes,
and keyboard shortcuts.

## Repository structure

```text
.
├── backend/
│   ├── priorscope/                 # Python package and FastAPI application
│   │   ├── api/                    # HTTP routers and application dependencies
│   │   ├── llm/                    # Provider protocol, adapters, presets, checks
│   │   ├── modes/                  # Solver/Researcher state machines and notebooks
│   │   ├── pipeline/               # Search, ranking, judging, verification, scoring
│   │   ├── sandbox/                # Node/Pyodide runner and sandbox installation
│   │   ├── sources/                # arXiv, Crossref, OpenAlex, Semantic Scholar
│   │   ├── static/                 # Built frontend bundled into the Python package
│   │   ├── bibliography.py         # Bibliography and citation exports
│   │   ├── config.py               # Environment and data-directory settings
│   │   ├── db.py                   # SQLAlchemy models and SQLite persistence
│   │   ├── security.py             # Passwords, sessions, encryption, throttling
│   │   └── cli.py                  # serve, doctor, backup, restore, and admin CLI
│   └── tests/                      # Backend, API, access-control, and end-to-end tests
├── frontend/
│   ├── src/                        # React/TypeScript source
│   │   ├── pages/                  # Welcome, projects, ideas, reports, models, etc.
│   │   ├── App.tsx                 # Routing and application shell
│   │   ├── api.ts                  # Typed browser-to-API calls
│   │   └── styles.css              # UI styling
│   ├── package.json                # Frontend dependencies and scripts
│   └── vite.config.ts              # Vite build configuration
├── docs/                           # Setup, architecture, operations, and user docs
├── eval/                           # Benchmark data
├── scripts/                        # Smoke test, UI E2E, evaluation, license audit
├── Makefile                        # Unix developer and operations commands
├── tasks.ps1 / tasks.cmd           # Windows equivalents
├── install.sh / install.cmd        # Cross-platform installation entry points
├── start.cmd                       # Windows start shortcut
└── pyproject.toml                  # Python package, dependencies, and CLI entry point
```

### Runtime connections

| Component | Connects to | Responsibility |
| --- | --- | --- |
| React UI | FastAPI JSON endpoints | User workflows, progress, reports, exports |
| FastAPI routers | SQLAlchemy session factory | Authentication, projects, providers, settings, reports, modes, library |
| API runtime | Thread pool with two workers | Keeps long-running searches and judgements out of request handlers |
| Pipeline | Sources and LLM adapters | Claims → queries → papers → judgements → verified evidence → score |
| Sources | arXiv, Crossref, Semantic Scholar, optional OpenAlex | Search, metadata, abstracts, and selected full text |
| LLM adapters | Ollama, OpenAI-compatible, Anthropic, other configured providers | Structured claim extraction, query generation, and paper judgement |
| SQLite | User data directory | Users, projects, ideas, papers, reports, settings, audit data, and cached work |
| Static bundle | `backend/priorscope/static/` | Production UI served by FastAPI and included in the wheel |

The frontend is not served by a separate production server. The Vite build is
copied into `backend/priorscope/static/`, and the FastAPI application serves it
alongside the API. During development, Vite can run separately against the
backend.

## Commands

The installed CLI works from any directory:

```text
priorscope serve                         Start the web application
priorscope serve --port 9000             Start on another port
priorscope doctor                        Diagnose installation and runtime
priorscope create-admin                  Create an administrator
priorscope reset-password                Reset an account password
priorscope list-users                    List local accounts
priorscope backup --out backup.zip       Create a backup
priorscope restore backup.zip             Restore while the app is stopped
priorscope sandbox-install                Install sandbox runtime assets
priorscope uninstall [--purge]           Remove the app; optionally delete data
```

All commands accept the global `--data DIR` option. Operational details,
backup behavior, restore safeguards, and uninstall semantics are in
[docs/OPERATIONS.md](docs/OPERATIONS.md).

## Configuration and data

Precedence is: `PRIORSCOPE_*` environment variables, the data folder's
`.env`, then defaults. On first start, Priorscope generates a secret key in
the data folder. Back up that key with the database; without it, encrypted
provider keys cannot be read.

| Variable | Default | Purpose |
| --- | --- | --- |
| `PRIORSCOPE_DATA` | Per-user application folder | Database, secret key, cache, and runtime data |
| `PRIORSCOPE_HOST` | `127.0.0.1` | Bind address; changing it exposes the service |
| `PRIORSCOPE_PORT` | `8765` | HTTP port |
| `PRIORSCOPE_SECRET_KEY` | Generated | Encrypts stored provider keys |
| `PRIORSCOPE_OFFLINE` | `0` | Blocks online search and non-local providers |
| `PRIORSCOPE_MULTI_USER` | `0` | Enables shared-machine defaults and restrictions |
| `PRIORSCOPE_OPEN_SIGNUP` | `0` | Allows non-admin account creation |
| `PRIORSCOPE_ALLOW_PRIVATE_URLS` | `1` single-user, `0` multi-user | Allows provider URLs on private addresses |
| `PRIORSCOPE_CONTACT_EMAIL` | Empty | Identifies requests to Crossref's polite pool |

Default data locations are `%LOCALAPPDATA%\\Priorscope` on Windows,
`~/Library/Application Support/Priorscope` on macOS, and
`~/.local/share/priorscope` on Linux. An existing `./data` database is retained
for compatibility. See [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for the
complete reference.

For unattended installation:

```bash
PRIORSCOPE_ADMIN_USER=alice PRIORSCOPE_ADMIN_PASSWORD='a-long-passphrase' ./install.sh --yes
```

```powershell
$env:PRIORSCOPE_ADMIN_USER="alice"
$env:PRIORSCOPE_ADMIN_PASSWORD="a-long-passphrase"
.\install.cmd --yes
```

Passwords must contain at least 10 characters.

## Development

Install the Python development environment and frontend dependencies:

```bash
make dev-install
cd frontend
npm ci
cd ..
```

Run the backend in development:

```bash
make dev
```

Build the production frontend bundle:

```bash
make build-ui
```

Run the checks that cover the repository:

```bash
make test
make smoke
make license-audit
```

On Windows, use the equivalent task runner:

```powershell
.\tasks.cmd test
.\tasks.cmd smoke
.\tasks.cmd build-ui
```

When adding functionality:

- add project-aware routes through the shared `Proj` dependency;
- update the access-control inventory tests for new project routes;
- add source adapters through the `Source` abstraction and register their terms;
- add providers through the `Provider` protocol and provider builder;
- keep model output schema-validated and keep report numbers code-computed;
- update directly related documentation and tests.

See [CONTRIBUTING.md](CONTRIBUTING.md) and
[docs/INTEGRATIONS.md](docs/INTEGRATIONS.md) for contributor conventions and
extension points.

## Documentation map

- [Setup](docs/SETUP.md) — complete Linux, macOS, Windows, model, and install instructions
- [User guide](docs/USER_GUIDE.md) — application workflows and pages
- [Architecture](docs/ARCHITECTURE.md) — scoring, trust boundaries, reuse, and extension points
- [Configuration](docs/CONFIGURATION.md) — environment variables and per-user settings
- [Operations](docs/OPERATIONS.md) — doctor, backup, restore, sandbox, upgrade, and uninstall
- [Providers](docs/PROVIDERS.md) — local servers, cloud APIs, and gateways
- [Sources](docs/SOURCES.md) — paper sources, terms, keys, and caching
- [Models](docs/MODELS.md) — hardware guidance and model behavior
- [Security](docs/SECURITY.md) — security design and threat considerations
- [Integrations](docs/INTEGRATIONS.md) — adding sources, providers, and integrations
- [Evaluation](docs/EVALUATION_GUIDE.md) — benchmark and model-quality evaluation
- [Troubleshooting](docs/TROUBLESHOOTING.md) — common installation and runtime problems
- [Design](docs/DESIGN.md) — design rationale and original plan
- [License audit](docs/LICENSES.md) — dependency license information
- [Changelog](CHANGELOG.md) — release history

## Known limitations

- No application-wide schema migration system exists. Back up before replacing
  the program folder; restore after upgrading. New nullable columns are added
  automatically at startup.
- The experiment sandbox requires Node.js and a platform network isolation
  mechanism. Experiments are disabled on Windows; notebooks can still be
  downloaded and run separately.
- No model provider is contacted during the automated test suite; live provider
  behavior depends on service availability, model quality, quotas, and network.
- OpenAlex requires a free API key. The default sources are arXiv, Crossref,
  and Semantic Scholar.
- PDF reports use built-in fonts, so characters outside Western European text
  may appear as `?`; Markdown and HTML exports preserve the source text.
- Search results, venue labels, and model judgements are aids for research
  review, not authoritative publication, legal, or novelty determinations.

## License

Priorscope is released under the [Apache License 2.0](LICENSE).
