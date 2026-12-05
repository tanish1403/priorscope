# Setup guide

Copy-paste commands for each operating system. Everything here is free. No Docker is needed.

**Honesty note:** the Linux path was tested end to end (clean copy, `install.sh --yes`, doctor, backup, restore). The Windows and macOS paths were written carefully but **not run**. If a step fails, `doctor` (below) tells you what is missing.

## 0. What you need

| Need | Why | Required? |
|---|---|---|
| Python 3.11+ | runs the app | `uv` installs it for you |
| `uv` | manages Python and the environment | the installer offers to install it |
| Node.js 20+ (22 LTS recommended) | builds the web UI once (when installing from source) and runs the experiment sandbox | needed for the UI build unless you have a prebuilt copy; needed for experiments |
| A language model | does the judging | yes, to run checks (a local Ollama model, or a remote API) |
| About 1 GB free disk, 6 GB+ RAM | app and a small model | see [MODELS.md](MODELS.md) |

## 1. Linux

```bash
# prerequisites (Debian/Ubuntu shown; use your package manager)
sudo apt update && sudo apt install -y curl unzip git
# Node.js 22 LTS (for the UI build and the sandbox), via nvm:
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash
. ~/.nvm/nvm.sh && nvm install 22

# get the project
unzip priorscope.zip && cd priorscope

# install (asks before installing anything; add --yes for no questions)
./install.sh

# start later
# open a NEW terminal, then, from any folder:
priorscope serve      # opens your browser
```

Open <http://127.0.0.1:8765> and log in with the admin account you created.

Experiment sandbox on Linux needs one of `bwrap` (bubblewrap) or `unshare`:

```bash
sudo apt install -y bubblewrap
make sandbox-install      # one-time download, needs internet
make doctor               # shows whether the sandbox is ready
```

## 2. macOS

```bash
# prerequisites
xcode-select --install                 # git and compilers
brew install node                      # Node.js (https://brew.sh to get brew)

unzip priorscope.zip && cd priorscope
./install.sh
make serve
```

Open <http://127.0.0.1:8765>. The experiment sandbox uses the built-in `sandbox-exec` (untested here):

```bash
make sandbox-install && make doctor
```

## 3. Windows 10/11

Use only the Windows commands in this section (not the Linux/macOS ones).

**Before you start (one time):**

1. Right-click the downloaded `.zip`, choose **Properties**, tick **Unblock** at the bottom if it appears, press OK, and *then* extract it. (If you already extracted it, run this in PowerShell inside the folder: `Get-ChildItem -Recurse | Unblock-File`.)
2. Install Node.js, which builds the web interface once: `winget install OpenJS.NodeJS.LTS`, then **open a new PowerShell window** so it is found.
3. Python is not needed: the installer gets it through `uv`.

**Install:** in the extracted folder, either double-click **`install.cmd`**, or in PowerShell:

```powershell
.\install.cmd
```

(In Command Prompt, type `install.cmd`.) It asks before installing `uv`, builds the interface, asks you to create the admin account (password of at least 10 characters), runs a health check, and starts Priorscope in your browser.

**Start (now and later):** open a **new** PowerShell or Command Prompt window (so Windows finds the new command) and run, from any folder:

```
priorscope serve
```

Your browser opens by itself. Press Ctrl+C in the window to stop it. Double-clicking **`start.cmd`** does the same thing.

Open <http://127.0.0.1:8765> if the browser does not open by itself.

**Why `.cmd` files?** PowerShell refuses to run unsigned `.ps1` scripts on many PCs ("is not digitally signed"). `install.cmd`, `tasks.cmd` and `start.cmd` start PowerShell with that check bypassed for that one run only, and change no system setting. Always use them instead of running `tasks.ps1` directly. If your PC is locked by an organisation policy that blocks even this, ask your administrator, or use WSL2 and follow the Linux steps.

**If the install stops with an error:** read the red `ERROR:` line, fix what it says, and run `install.cmd` again (it is safe to repeat). Common fixes are in [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

**Windows limit:** there is no network block for the sandbox on Windows, so the app refuses to run experiments there. You still get notebooks to run yourself. For experiments, use WSL2 and follow the Linux steps inside it.

## 4. Unattended install (all systems)

Set the admin account through environment variables so no prompt appears:

```bash
# Linux/macOS
PRIORSCOPE_ADMIN_USER=alice PRIORSCOPE_ADMIN_PASSWORD='a-long-passphrase' ./install.sh --yes
```
```powershell
# Windows PowerShell (do NOT run the Linux line above in PowerShell)
$env:PRIORSCOPE_ADMIN_USER="alice"; $env:PRIORSCOPE_ADMIN_PASSWORD="a-long-passphrase"; .\install.cmd --yes
```

Passwords need at least 10 characters. Without these variables and with `--yes`, no admin is created; open the address and create the first admin in the browser.

## 5. Install a model (Ollama, recommended)

Ollama is the default provider and keeps everything on your machine.

```bash
# Linux
curl -fsSL https://ollama.com/install.sh | sh
# macOS
brew install ollama
# Windows
winget install Ollama.Ollama
```

Then pull a model that fits your memory (see [MODELS.md](MODELS.md)):

```bash
ollama pull qwen2.5:7b          # 12 to 24 GB RAM
ollama pull qwen2.5:3b          # 6 to 12 GB RAM
ollama pull nomic-embed-text    # optional: better ranking of papers
```

In the app: **Models**, add a provider of type Ollama (`http://127.0.0.1:11434`), pick the model, run **Check model**, and set it as default.

### Other local tools, cloud APIs and gateways

On **Models**, **Add a model provider**, and pick from the list: LM Studio, llama.cpp, vLLM, Jan, Hugging Face servers (local); OpenAI, Claude, Gemini, Groq, OpenRouter, Hugging Face Inference Providers, Mistral, DeepSeek, xAI, Together, Fireworks, Cerebras, NVIDIA, GitHub Models (cloud); OmniRoute, FreeLLMAPI, LiteLLM or any OpenAI-compatible URL (gateways). Choosing one fills in the address and shows where to get a key. After adding, press **Load list from provider**, pick the model, save, and run **Check this model**. The full list and each service's quirks are in [PROVIDERS.md](PROVIDERS.md).

Keys are encrypted at rest. Cloud models and gateways receive your idea text and paper excerpts, so the app warns you; gateways are treated as remote even when they run on this computer.

**Free tiers** (Gemini, Groq, Cerebras, OpenRouter free models, FreeLLMAPI) have strict rate limits. Priorscope waits and retries, but a 20-paper check can take a while; lower "papers to judge" if you hit quota errors. Some free tiers use your prompts to improve their products.

## 6. Free source keys (optional)

On **Sources**:

- Add a contact email so Crossref puts you in its polite pool.
- Semantic Scholar: a free key raises the rate limit.
- OpenAlex: a free key is required before it can be turned on.

## 7. Check the install

```bash
make doctor          # Windows: .\tasks.cmd doctor   (smoke and test: .\tasks.cmd smoke / test)
make smoke           # starts a temporary server and exercises login/project/logout
make test            # full test suite (developers)
```

`doctor` prints `[ok]`, `[warn]` or `[FAIL]` per check with a fix line. A missing Ollama or sandbox is a warning, not a failure.

## 8. Everyday commands

| Task | Linux/macOS | Windows |
|---|---|---|
| Start | `priorscope serve` | `priorscope serve` |
| Different port | `priorscope serve --port 9000` | `priorscope serve --port 9000` |
| Create another admin | `priorscope create-admin` | `priorscope create-admin` |
| Backup | `make backup OUT=backup.zip` | `.\tasks.cmd backup --out backup.zip` |
| Restore (app stopped) | `make restore FILE=backup.zip` | `.\tasks.cmd restore backup.zip` |
| Rebuild UI after changing it | `make build-ui` | `.\tasks.cmd build-ui` |
| Licence audit | `make license-audit` | `.\tasks.cmd license-audit` |
| Uninstall, keep data | `priorscope uninstall` then `uv tool uninstall priorscope` | same |
| Uninstall and delete data | `... uninstall --purge` | same |

## 9. Updating

There is no `upgrade` command. Safe procedure:

```bash
make backup OUT=before-upgrade.zip
# unzip the new version into a NEW folder, then:
cd new-priorscope && ./install.sh --no-start
make restore FILE=../before-upgrade.zip      # with --data pointing at the new data folder if you changed it
make doctor && make serve
```
