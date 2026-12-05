# Changelog

## Unreleased

### Merged with 0.1.5 from GitHub
- This copy (0.1.4 plus the work below) and the 0.1.5 release on GitHub were combined. Everything listed under 0.1.5 is included, except its claims graph map and Suggest differentiators, which the new evidence map and Better directions replace. Who to cite is a report tab; the extra export formats are under Download, More.

### A clearer, more professional report
- New look: a calm slate workspace with one teal accent, in light and dark. Colour is kept for meaning: red anticipates, amber partial overlap, indigo related only, grey unrelated. Numbers and paper and claim ids (P3, C2) are in monospace. One bundled font family (Instrument Sans) replaces the display font, and the gradients and glows are gone.
- **Hide papers and see what overlap remains.** Hide any paper from the Papers list or beside its evidence. The overlap, each claim's score and the verdict are worked out again at once with the server's own rules (`frontend/src/whatif.ts` mirrors `pipeline/scoring.py`), and the verdict panel shows the before and after. Hidden papers are remembered per report in this browser; the saved report and its exports never change.
- Claims are now a sidebar with a visible scrollbar, ‹ › buttons to step through them and each claim's overlap; on narrow windows it becomes a dropdown. The claims × papers grid can show every paper, not only the first 16.
- Plain-language help: the verdict says what it means, **How the N% is worked out** explains the number, and the legend says what each label means.
- Fixes: on phones the top bar no longer stretches while a page loads, and the stats fit two per row. Light and dark pass an axe WCAG 2 AA check on every report tab.

### Fixed: checks failing with "Unexpected error: IntegrityError"
- Databases created by an earlier version have a required `papers.venue` column that the current code didn't fill, so every new paper failed to save and every check failed while searching. `venue` is back on the paper model with an empty default, and existing databases work unchanged with no migration.
- At startup, a warning is logged for any required database column that this version doesn't know about.
- A crashed check's error now names the database constraint, for example `NOT NULL constraint failed: papers.venue`, instead of only the error type.

### Start from files
- Drop files on the Desk, on **New idea**, on an idea's page or on **Your results**: PDF, Word (`.docx`), PowerPoint (`.pptx`), Excel (`.xlsx`), CSV/TSV, Python (`.py`), Jupyter (`.ipynb`), Markdown, LaTeX and text. Up to 8 files of 15 MB each are read in memory and never stored.
- Code reads them with no new dependencies. Office files are read as zipped XML with size limits against zip bombs, and Python is parsed with `ast` and never run. Papers are split by section heading: abstract, introduction and method go to the idea, and experiments, results and tables go to results data. Code yields its concept from docstrings, comments, names, settings and the libraries it imports. Notebooks also give their printed results.
- You review and edit both parts before saving. **Draft a short idea with the model** turns the material into problem, method, setting and what is new, and each line becomes a starting claim. If there is no model, or it fails, code picks the sentences instead.
- A new idea can carry its starting claims and its first results entry ("From uploaded files"), so you don't add them separately.
- Fixes after first use:
  - CSV and text files saved by Excel in Windows-1252 are no longer garbled. UTF-16 is used only when the file starts with its byte-order mark.
  - Empty files, and files with nothing readable in them, are reported instead of silently giving nothing.
  - LaTeX: the preamble and formatting commands are removed, and `\title{…}` gives the suggested title.
  - The suggested title skips arXiv stamps, DOIs, links and e-mail lines.
  - Word: text in content controls is read, and text boxes are no longer read twice.
  - Older Jupyter notebooks (format 3) are read.
  - If the running server is older than the page, uploads now say to restart `priorscope serve`. Before, they showed "Method Not Allowed".
- New routes: `GET /api/ingest/formats`, `POST /api/ingest` (multipart `files`) and `POST /api/ingest/draft`. They need a signed-in user and CSRF, and touch no project data. `POST /api/projects/quick` and `POST /api/projects/{pid}/ideas` accept optional `claims` and `results` (and `title` for quick).

### Sturdier with smaller models
- Model replies are repaired against the expected JSON shape before validation: lenient parsing (fences, trailing commas, Python literals, cut-off replies, unclosed think blocks), near-miss labels mapped to the allowed ones, a bare list wrapped, over-long text truncated, and invalid list items dropped. The retry prompt now shows a small example of the expected shape.
- Claim extraction and query writing fall back to code when the model fails. Ideas with more than four claims are judged three claims at a time, and claims the model skipped are asked about again on their own. Claim ids like `"1"` are read as `C1`.
- Quotes shortened with "..." are verified piece by piece, in order. Judge and scoring prompts are unchanged, so re-check reuse still works.

### A more interactive report and a new look
- New "spectral" theme (violet ink, lilac paper, a deep aubergine dark mode, a violet to rose accent gradient). Verified quotes are marked in mint. Fonts are still bundled, so nothing loads from the network.
- The report opens with a verdict hero (overlap dial, confidence bar, coverage tiles) and claim cards that focus the whole report on one claim. Below them are five tabs, each with its own link: an **Evidence map** (your idea in the centre, papers placed by relevance, shaped and coloured by their strongest label, sized by citations, with the selected paper's quotes beside it and keyboard navigation), **Papers** (search, label filters, sort), **Claims × papers** (a heat grid with a cross-hair), **Next steps** (the research tools) and **How it was searched**.

### Citation expansion
- A novelty check now also follows the references and citations of the 3 closest papers through the Semantic Scholar Graph API (`/paper/{id}/references` and `/citations`), up to 20 new papers per seed. They are deduplicated by paper key, ranked with the keyword results and judged like any other paper, so earlier work that uses different words can still be found. Uses Semantic Scholar's rate limiter and the 7-day cache; off in offline mode and when Semantic Scholar is not enabled. Judge and scoring prompts are unchanged, so re-checks can still reuse judgements.
- On by default, per check: a checkbox on the idea page, and `expand_seeds` (0 to 10, 0 = off) and `expand_per_seed` (1 to 50) on `POST /api/projects/{pid}/ideas/{iid}/versions/{ver}/check`. Retry and resume keep the setting of the original report.
- The report's **What was searched** section, the Markdown and PDF exports, coverage (`papers_from_expansion`, `expansion_seeds`, `expansion_papers_judged`) and the reproducibility record (`citation_expansion`) say how many papers came from expansion. Each graph request is in the search log, and those papers are marked "found by following citations". Expansion requests do not count as queries in the confidence score.

### Research help built on a report
- **Better directions** (on the report page): when an idea is already largely published, the model proposes up to 4 alternative directions that keep your goal but move away from the closest papers. Each says what changes, which papers it steps away from (checked: references to papers not in the report are removed), why it should differ, a first experiment and the main risk. **Check this direction** (or **Check all**) saves it as a new idea and runs a full novelty check; the section then ranks the checked directions by overlap, computed by code, and says plainly when none beats the original. Replaces the old one-shot "Suggest differentiators" button (earlier suggestions still show).
- **Benchmarks these papers report**: the datasets, metrics and scores the closest papers state. A row is kept only if its quote is found in the paper text and contains the value.
- **Related-work draft**: one to three paragraphs written only from the verified quotes, with `[P1]` citations linked to the papers. Citations to papers not in the report are removed and numbers not in the sources are flagged. Copy the text with references, or download BibTeX.
- **Your results** (on the idea page): paste metrics, a results table or a training log. Code reads the numbers and ticks a checklist (baseline, seeds and spread, dataset and split, ablation, cost, a metric the papers use). The model review gives an assessment, what is missing (by priority), questions for you, concrete next steps (with the papers they rest on), and comparisons with reported scores. A comparison is shown only if both numbers are found: yours in your text, theirs in a verified quote. Answer the questions to save a follow-up entry and get a new review; a table tracks each metric across entries.
- Markdown export includes the directions, benchmarks and related-work draft. Project export and import include results entries and keep the links from directions to their checks.
- Deleting an idea now asks first.
- New API routes (all behind the shared project access check): `POST /api/projects/{pid}/reports/{rid}/alternatives`, `POST .../alternatives/{n}/check`, `GET .../alternatives/status`, `POST .../benchmarks`, `POST .../related-work`, and `GET|POST /api/projects/{pid}/ideas/{iid}/results`, `POST .../results/{eid}/review`, `DELETE .../results/{eid}`. New table `result_logs` (created automatically).

### Interface
- Phones and narrow windows: the sections are now a labelled tab bar at the bottom of the screen, and **Sign out** and the theme switch stay in the top bar (before, Sign out disappeared and the section icons had no names for screen readers). No page scrolls sideways any more: wide tables scroll inside themselves.
- Breadcrumbs on every project page (Projects / project / idea / report). The **Projects** link now goes to the Projects page (it went to the Desk). Idea, report and run pages have their own page heading instead of repeating the project header and its Delete button.
- Report: the downloads are one group (**Download: PDF, Markdown, BibTeX**) next to the title; headings are in order.
- A theme switch in the side bar (Match device, Light, Dark), the same choice as on the Settings page.
- The browser tab title names the page you are on, a new page opens at the top with keyboard focus in its content, and **Ctrl + Enter** (or Cmd + Enter) starts a check from the Desk.
- Deleting a note now asks first. Project Delete buttons are quieter until you point at them.
- Checked with axe-core (WCAG 2 A/AA and best practices) on the Desk, Projects, idea, report, run and notes pages, in light and dark themes and at phone width: no violations.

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
