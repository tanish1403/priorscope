# User guide

## The pages

| Page | What it is for |
|---|---|
| Projects | Your projects. Each holds ideas, reports, runs, notebooks and notes. Other users never see them. |
| Models | Add providers, list their models, run the model check, choose the default. |
| Sources | Turn paper sources on or off; add API keys and a contact email. |
| Settings | Privacy mode, offline mode (admin), theme, export, delete my data. |
| Health | Doctor checks, hardware and model-size guidance, sandbox status. |

On a wide screen the pages are in the side bar on the left; on a phone or a narrow window they are in a bar at the bottom of the screen, and **Sign out** and the theme switch are at the top. Inside a project, the line above the page title (for example *Projects / Radar study / Radar guided depth / Report 3*) shows where you are; each part is a link back. The theme switch steps through *Match device*, *Light* and *Dark*, and is the same setting as on the Settings page.

On the Desk, **Ctrl + Enter** (Cmd + Enter on a Mac) starts a check from the idea box.

## Check an idea

1. **Projects → New project**, open it, and add an **Idea**: paste text, or upload a draft PDF (text is extracted locally).
2. **Extract claims.** The model splits the idea into short claims (problem, method, setting, contribution). Edit, delete or add claims; a check is only as good as these.
3. **Estimate** shows roughly how many papers, how many model calls and how long, before you spend anything.
4. **Run check.** It writes search queries, searches your enabled sources (rate-limited, cached 7 days), removes duplicates, ranks papers, follows the references and citations of the 3 closest papers on Semantic Scholar (adds up to 60 papers that keyword search can miss; untick **Also follow references and citations** to skip it, see [Sources](SOURCES.md#citation-expansion-semantic-scholar-graph-api)), ranks again, optionally fetches arXiv full text for the top few, and has the model judge each paper against each claim.
5. **Read the report.**
   - *Verdict* is one of: no anticipating evidence found, partial overlap found, parts appear already published, largely already published, or inconclusive. It is a computed summary, never a statement that the idea is novel.
   - *Confidence* (low, medium, high) says how far to trust it, with reasons (few papers, abstracts only, a source failed, quotes dropped).
   - *Closest papers* show the label, the quote, and where it came from. Only quotes that matched the stored text are shown; the count of dropped quotes is displayed.
   - *What was searched* lists the queries, which sources answered, and how many papers came from citation expansion and how many of those were judged.
   - *Reproducibility record*: model, prompts hash, sources, settings. (including the citation-expansion settings and counts).
6. Below the papers, three tools build on the report (see [Research help](#research-help)): **Better directions**, **Benchmarks these papers report**, and **Related-work draft**. **Download** (next to the report title) gives PDF, Markdown or BibTeX. The PDF uses built-in fonts, so non-Western characters show as `?`.
7. Edit the idea (this saves a new version) and check again to see the **timeline** of versions and verdicts.
8. **Compare versions** (on the idea page, once there are two or more versions) shows a word-level diff, which claims were added or removed, and the overlap each version had when last checked. Added text is underlined, removed text is struck through, and both are labelled for screen readers.

### Re-checking and resuming

- **Re-check, only judge new papers**: starts a new check of the same version but does not send a paper to the model again if an earlier report already judged it. This is allowed only when the claims, prompts and model are unchanged; otherwise everything is judged fresh. Reused quotes are checked against the stored paper text again, and the report says how many judgements were reused. Searching still runs (it is cached for 7 days), so newly published papers can appear.
- **Re-check from scratch**: asks the model about every paper again.
- **Resume**: if a check fails or the app was restarted mid-run, **Resume** starts a new report that reuses every paper already judged (same rules as above), so you do not repeat hours of local-model work. Papers whose quote was dropped are judged again.

### First-run setup

The first time you open Projects, a banner offers a four-step setup: check this computer, add a model, run the model check, and create a sample idea. You can skip it, and open it any time at `/welcome`.

Always open the quoted papers yourself before dropping or keeping an idea.

## Research help

Everything here is written by your model and labelled as suggestions. What code checks is listed for each tool.

**Better directions** (report page). Use it when the verdict says the idea is largely or partly published. The model reads the per-claim overlap and the verified quotes, and proposes up to 4 directions: a new setting, a different method, a new problem, a combination, or a narrower question. Each shows what changes, which papers (P1, P2...) it steps away from, why it should differ, a first experiment and the main risk. References to papers that are not in the report are removed. **Check this direction** saves it as a new idea in the same project and runs a normal novelty check; **Check all** does every one. As checks finish, the section names the direction with the least overlap, compared with your original idea, or says that none is better yet. **Suggest different directions** replaces the list (ideas already saved stay in the project).

**Benchmarks these papers report** (report page). The datasets, metrics and scores the closest papers state, so you know what your results will be compared with. Every row's quote was found in the paper text and contains the value; rows that fail are counted, not shown. Abstracts often leave numbers out, so checks that read full text (arXiv) find more.

**Related-work draft** (report page). One to three paragraphs that cite only papers in the report, as [P1], [P2]. Citations to other papers are removed, and any number not found in the papers' text is listed for you to check. **Copy text and references** puts the text and a reference list on the clipboard; **BibTeX** downloads the entries.

**Your results** (idea page). Paste what your experiment produced: lines like `AbsRel: 0.140`, a Markdown table, or a log. Then:

- *Numbers read by code* shows what was understood. Write `name: value` if a number was missed.
- The *checklist* is decided by keyword rules, not by the model: baseline, repeated runs with spread, dataset and split, ablation, cost, and whether you used a metric the closest papers report (after **Find their benchmarks** on the report).
- The *review* uses the latest finished report of the idea. It gives an assessment, what is missing (high, medium, low), questions for you, next steps with their effort and the papers they rest on, and comparisons with reported scores. A comparison appears only if your number is in your text and theirs is in a verified quote. Numbers in the review that are in neither are flagged.
- **Add details and review again** saves your answers with the original text as a new entry, so both reviews are kept. Once two entries share a metric, *Your numbers over time* shows it side by side.

What leaves your computer: these tools send the idea, the paper excerpts and (for the review) your results text to the model you configured. With a local model nothing new leaves; with a remote model it goes to that provider.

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
