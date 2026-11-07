# Changelog

## 0.1.5 (2026-11-07)
- **Find papers**: search any topic across your enabled sources, merged and ranked by a visible formula, with venue shown and a star for venues on a built-in list of widely recognised journals and conferences (not an official ranking). Filters, year chart, sorting, selection.
- **References**: BibTeX (proper entry types, escaping, unique keys), RIS, CSL-JSON and plain lists for any selection, report or run. Venue is now stored for papers from all four sources (older databases are upgraded automatically).
- **Who to cite** on every report, with a reason for each paper.
- **Pipelines**: chain Solver and Researcher stages in any valid combination, with a stage builder that adds and removes dependencies for you and a combined Markdown export.
- **Evidence map** (claims and papers as a graph, keyboard accessible), live progress bar with elapsed time, **Ctrl K command palette**, shareable single-file HTML report, export menus.
- **Fix: a check crashed with `UnicodeEncodeError ... surrogates not allowed`.** Some papers' text contains half of a Unicode character pair (typically maths letters), which cannot be stored. All text and JSON is now cleaned on its way into the database (valid pairs kept, a lone half becomes U+FFFD). Press Retry on a report that crashed this way.
- Version number now reads 0.1.5.
- Sign-in help: the screen now explains why there is no Create account button once the first account exists. New `priorscope reset-password` and `priorscope list-users`, opt-in `priorscope serve --open-signup` (normal accounts only, off by default). `create-admin` now rejects usernames the sign-in form could not accept.
- **Merge ideas**: combine two to six ideas into a new one (claims unioned and de-duplicated, pairwise wording overlap computed by code, optional model rewording that cannot add content). `POST /api/projects/{id}/ideas/merge`.
- Run papers show venue with a star for listed venues.
- New endpoints: `POST /api/discover`, `GET /api/bibliography`, `GET /api/projects/{id}/reports/{id}/citations`, `GET /api/pipeline-options`; report export formats `html`, `ris`, `csl`, `text`.

## 0.1.4 (2026-11-06)
- `priorscope serve` is now the single command to start the app, from any folder. The installer installs it as a normal command (`uv tool`), `serve` opens your browser by default, and data lives in your user folder (an existing `./data` is still used).
- Blank page fix: the app now sends explicit file types for its scripts and styles (some Windows PCs label `.js` as plain text, so browsers refused to run it), shows a clear message if the interface is not built, and the page itself says "Loading Priorscope" instead of staying empty. `priorscope doctor` checks all of this.
- New interface: the Desk (paste an idea and start), a rail with icons, a verdict gauge, a claims by papers evidence matrix, highlighted verified quotes, a progress pipeline for running checks, bundled fonts (no network fonts), light and dark themes. Automated accessibility checks pass in both themes.
- New endpoints: `GET /api/projects/overview`, `POST /api/projects/quick`. `doctor` reports GPU acceleration.

## 0.1.3 (2026-11-06)
- Windows fix: the installer failed on Windows PowerShell 5.1 because `uv`'s normal progress output (stderr) was treated as an error, and running `tasks.ps1` directly was blocked by script signing. `tasks.ps1` now checks exit codes itself, calls `npm.cmd`, passes `--out`/`--port` options through, and prints a clear `ERROR:` line.
- New `tasks.cmd` and `start.cmd` wrappers (bypass script signing for one run). Docs now use them.
- Tested the PowerShell script end to end under PowerShell 7 on Linux (install, doctor, backup, restore, serve, test). Windows PowerShell 5.1 itself still could not be run here.

## 0.1.2 (2026-11-06)
- Provider presets (local tools, cloud APIs, gateways) served to the UI; docs generated from the same catalogue.
- Sturdier OpenAI-compatible adapter: retries on rate limits and outages, adapts to rejected parameters, strips reasoning blocks, clearer errors, optional extra headers.
- Gateways (OmniRoute, FreeLLMAPI, OpenRouter, Hugging Face router, LiteLLM) are treated as remote even on 127.0.0.1.
- Additive database upgrade for new columns.
- `serve` checks the port and can open the browser (`--open`); GPU detection covers Apple Silicon and AMD.
- Tests run on Python 3.11, 3.12 and 3.13 (3.11 and 3.12 run here; CI matrix added for all three).

## 0.1.1 (2026-11-06)
- PDF export of reports (reportlab, BSD).
- Version compare: word-level diff, claim changes, per-version overlap.
- Re-check that reuses earlier judgements (same claims, prompts and model; quotes re-verified).
- Resume of failed or interrupted checks, built on the same reuse.
- First-run setup wizard and per-user "onboarded" setting.
- Tests: 62 backend tests; the UI end-to-end run covers all of the above with axe checks.

## 0.1.0 (2026-11-05)
First complete build.
- Novelty checker with verified quotes, code-computed scoring, confidence and reproducibility record.
- Sources: arXiv, Crossref, Semantic Scholar, OpenAlex (key required); rate limits, cache, dated terms.
- Providers: OpenAI-compatible, Ollama, Anthropic; model check; hardware guidance.
- Solver and Researcher modes with approval gates, notebooks with real-run numbers only.
- Pyodide sandbox behind an OS network block (Linux tested; macOS untested; none on Windows).
- Accounts (Argon2id, sessions, CSRF, throttling), per-user projects, export/import, data deletion.
- Installers for Linux/macOS/Windows, doctor, backup, restore, uninstall, CI workflow (not yet run), licence audit.
- Known gaps: no upgrade command or migrations, CORE source not built, no real-model evaluation yet.
