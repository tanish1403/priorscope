# Priorscope

Check whether a research idea is already published. Paste an idea, or drop in your paper, draft, slides, code, notebook or results sheet, and Priorscope searches free paper sources, has *your* model judge the closest papers, and shows the evidence: the papers, the exact quotes, and a confidence level. Every quote is checked against the stored paper text, and every number is computed by code, not by the model.

**Priorscope never claims to prove novelty.** "No anticipating evidence found" means exactly that, for the papers it judged on the day it searched.

Free and open source (Apache-2.0). Local-first: it binds to `127.0.0.1`, stores everything in one SQLite file, and needs no Docker.

## Quick start

```bash
# Linux / macOS (needs Node.js 20+ to build the UI once)
unzip priorscope.zip && cd priorscope
./install.sh
```
```powershell
# Windows (needs Node.js: winget install OpenJS.NodeJS.LTS, then open a NEW window)
# Unblock the zip first (right-click > Properties > Unblock), then extract and run:
.\install.cmd
```

Then, in a **new** terminal window (so the new command is found), from any folder:

```
priorscope serve
```

That is the one command that starts Priorscope. It opens your browser at <http://127.0.0.1:8765>. Stop it with Ctrl+C. If the page does not appear or is blank, run `priorscope doctor` and see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md). Install a model (`ollama pull qwen2.5:7b`) and add it on the **Models** page. Full commands for every OS, unattended install, model setup, updating and uninstalling are in **[docs/SETUP.md](docs/SETUP.md)**.

The installer sets up `uv`, installs the `priorscope` command (the web UI is built first and packed inside it, so Node.js 20+ is needed once), creates a secret key (no default passwords) and asks you to create the admin account. Your data lives in your user folder, not in the project folder, so `priorscope serve` works from anywhere.

## Use

1. **Models** page: add a model from the preset list. Ollama is the default. Also: LM Studio, llama.cpp, vLLM, Hugging Face servers; OpenAI, Claude, Gemini, Groq, OpenRouter, Hugging Face Inference Providers, Mistral, DeepSeek, xAI and more; gateways such as OmniRoute, FreeLLMAPI and LiteLLM; or any OpenAI-compatible URL. See [docs/PROVIDERS.md](docs/PROVIDERS.md). Run the **model check** before trusting a model.
2. Create a project, add an idea, review the extracted claims (you can edit them), and run the check.
3. Read the report. Each verdict links to the closest papers and verified quotes. A reproducibility record lists the model, prompts hash, sources and settings.
4. **Solver** and **Researcher** modes walk through a problem or a field step by step; you approve each step. Experiments run only in the sandbox.

## Documentation

- [Setup guide (all OS, copy-paste commands)](docs/SETUP.md)
- [User guide](docs/USER_GUIDE.md)
- [Configuration reference](docs/CONFIGURATION.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Contributing](CONTRIBUTING.md) and [Changelog](CHANGELOG.md)
- [Model providers and gateways](docs/PROVIDERS.md)
- [Integrations and extending](docs/INTEGRATIONS.md)
- [Models and memory](docs/MODELS.md)
- [Sources and terms](docs/SOURCES.md)
- [Privacy and security](docs/SECURITY.md)
- [Operations: doctor, backup, restore, sandbox, uninstall](docs/OPERATIONS.md)
- [Evaluation](docs/EVALUATION_GUIDE.md)
- [Design (as built, with original plan)](docs/DESIGN.md)
- [Dependency licences](docs/LICENSES.md)

## Known limits (read these)

- The CI workflow, the Windows scripts and the macOS sandbox path were written but **have not been run** by the author. Expect to fix things.
- The model-quality evaluation has **not been run against a real model**. Run `scripts/eval.py` yourself (see the evaluation guide).
- The experiment sandbox needs Node.js and an OS network block (Linux `bwrap`/`unshare`, macOS `sandbox-exec`). On Windows there is no network block, so **running experiments is disabled there**; notebooks are still generated for you to run.
- Sandbox packages (numpy, pandas, scikit-learn, matplotlib) install from a CDN on first use and that step is untested. PyTorch and OpenCV cannot run in it.
- New columns are added to an old database automatically, but there is no full migration system and no `upgrade` command: upgrade by back up, replace the folder, restore.
- No model provider was tested live (only against simulated servers). Windows and macOS installers are untested.
- PDF reports use built-in fonts, so characters outside Western European text appear as `?` (Markdown export keeps them).
- Resume is tested by simulating an interrupted report, not by killing a live server.
- OpenAlex now requires a (free) API key; the default sources are arXiv, Crossref and Semantic Scholar.
