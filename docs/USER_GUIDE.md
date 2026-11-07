# User guide

## The pages

| Page | What it is for |
|---|---|
| Projects | Your projects. Each holds ideas, reports, runs, notebooks and notes. Other users never see them. |
| Models | Add providers, list their models, run the model check, choose the default. |
| Sources | Turn paper sources on or off; add API keys and a contact email. |
| Settings | Privacy mode, offline mode (admin), theme, export, delete my data. |
| Health | Doctor checks, hardware and model-size guidance, sandbox status. |

## Check an idea

1. **Projects → New project**, open it, and add an **Idea**: paste text, or upload a draft PDF (text is extracted locally).
2. **Extract claims.** The model splits the idea into short claims (problem, method, setting, contribution). Edit, delete or add claims; a check is only as good as these.
3. **Estimate** shows roughly how many papers, how many model calls and how long, before you spend anything.
4. **Run check.** It writes search queries, searches your enabled sources (rate-limited, cached 7 days), removes duplicates, ranks papers, optionally fetches arXiv full text for the top few, and has the model judge each paper against each claim.
5. **Read the report.**
   - *Verdict* is one of: no anticipating evidence found, partial overlap found, parts appear already published, largely already published, or inconclusive. It is a computed summary, never a statement that the idea is novel.
   - *Confidence* (low, medium, high) says how far to trust it, with reasons (few papers, abstracts only, a source failed, quotes dropped).
   - *Closest papers* show the label, the quote, and where it came from. Only quotes that matched the stored text are shown; the count of dropped quotes is displayed.
   - *Reproducibility record*: model, prompts hash, sources, settings.
6. **Suggest** asks the model how to differentiate the idea, using only the verified evidence. **Export** gives Markdown, BibTeX or PDF. The PDF uses built-in fonts, so non-Western characters show as `?`.
7. Edit the idea (this saves a new version) and check again to see the **timeline** of versions and verdicts.
8. **Compare versions** (on the idea page, once there are two or more versions) shows a word-level diff, which claims were added or removed, and the overlap each version had when last checked. Added text is underlined, removed text is struck through, and both are labelled for screen readers.

### Re-checking and resuming

- **Re-check, only judge new papers**: starts a new check of the same version but does not send a paper to the model again if an earlier report already judged it. This is allowed only when the claims, prompts and model are unchanged; otherwise everything is judged fresh. Reused quotes are checked against the stored paper text again, and the report says how many judgements were reused. Searching still runs (it is cached for 7 days), so newly published papers can appear.
- **Re-check from scratch**: asks the model about every paper again.
- **Resume**: if a check fails or the app was restarted mid-run, **Resume** starts a new report that reuses every paper already judged (same rules as above), so you do not repeat hours of local-model work. Papers whose quote was dropped are judged again.

### First-run setup

The first time you open Projects, a banner offers a four-step setup: check this computer, add a model, run the model check, and create a sample idea. You can skip it, and open it any time at `/welcome`.

Always open the quoted papers yourself before dropping or keeping an idea.

## Find papers on a topic

Open **Find papers** (or press **Ctrl K** and type "find"). Type a topic and Priorscope searches every source you enabled, merges duplicates, and ranks the results with a formula shown on the page: `0.45*relevance + 0.20*citations + 0.10*recency + 0.25*(published in a listed venue)`. Your model, if you have one, only adds extra search words. It never ranks or labels a paper.

- **Listed venues.** A star means the venue is on a built-in list of widely recognised journals and conferences (mostly computer science and general science, in `backend/priorscope/venues.py`; edit it for your field). It is a convenience, not an official ranking, and a paper's venue can be missing or outdated in its source.
- **Filters.** Only listed top venues, hide preprints, since a year, venue type buttons, sort by best match / newest / most cited, and click a bar in the year chart to show one year.
- **References.** Tick the papers you want, then **Copy BibTeX**, **Download .bib**, or pick RIS (Zotero, EndNote, Mendeley), CSL-JSON (Zotero, Pandoc) or a plain reference list. Entries use the right type (article, inproceedings, or arXiv misc), escape special characters and give each paper a unique key.

## Who to cite

Every finished report has a **Who to cite** panel: papers whose verified quotes show they already cover a claim (cite and contrast), papers that are closely related (cite as related work), and highly cited background. Each comes with the reason. Untick what you do not want, then export. A paper that is not listed can still deserve a citation, so use **Find more papers on this topic**, and check each reference before you cite it.

## Merge ideas

On a project's **Ideas** tab tick two to six ideas and press **Merge ideas**. You get a new idea (the originals stay untouched) whose claims are the union of theirs with duplicates removed (up to the 8 a version holds, taken evenly from each idea). Choose **Join as written**, or **Let my model reword them** into one coherent description; the model is told to add nothing that is not in your ideas, and you are asked to read and edit the result before checking it. Priorscope also tells you, by plain word counting, how much wording each pair of ideas shares.

## Pipelines: combine modes

On a project's **Runs** tab choose **Full pipeline** (known approaches and new directions in one run, ending with one combined Markdown report) or **Build your own**: tick any stages and Priorscope adds what each one needs and removes what depended on a stage you untick. Every stage still waits for your approval. Export the finished run as Markdown, and its papers as BibTeX, RIS or CSL-JSON.

## Seeing the evidence

A report shows the claims against papers as a **Matrix** or as a **Map**: your claims in the middle, the closest papers around them, and a line for each overlap (solid red = anticipates, dashed = partial, dotted = related). Hover or focus to follow lines, select a paper to jump to its quote. Shapes and line styles carry the meaning, not only colour. Export a report as Markdown, BibTeX, PDF, or a single shareable `.html` page that opens offline.

## Shortcuts

**Ctrl K** (Cmd K on a Mac) opens the command palette: jump to any page, recent check or project, start a check, find papers, or switch theme. Arrow keys and Enter choose; Esc closes.

## Solver mode (a problem)

Steps: decompose → search → approaches → baseline → run → review. You approve or edit every step, and you can go **Back** (it removes the last step and its artifact). Approaches are ranked by a code-computed score (support 0.40, recency 0.25, citations 0.20, verified result 0.15).

## Researcher mode (a field)

Steps: decompose → search → map the field → directions → novelty check → design → run → review. Same approval gates.

## Baseline notebooks

The app writes the explanatory text; numbers and plots appear only if the code really ran in the sandbox. Any number in model prose that is not in a real run's output is flagged. If the sandbox is unavailable, the notebook says it was not executed by the app. Download it from the notebook list and run it yourself.

## Privacy modes

- **Offline**: only calls to a local model; no paper search; works on cached papers.
- **Local model, online search**: queries derived from your idea go to enabled sources.
- **Remote model**: idea text and excerpts go to the provider.

## Your data

Export a project as a zip and import it into another install; delete a project; or delete all your data from Settings.

## Reading results responsibly

A "no evidence found" result covers only the papers judged, from the sources that answered, on the day searched. Unpublished work, other languages, paywalled full text, and sources not enabled are invisible to it.
