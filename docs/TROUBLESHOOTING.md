# Troubleshooting

Run `make doctor` (Windows: `.\tasks.cmd doctor`) first; it prints a fix for each problem.

| Symptom | Cause and fix |
|---|---|
| A check shows "failed" and the window printed `UnicodeEncodeError: ... surrogates not allowed` | Fixed in 0.1.5. Run `.\install.cmd` again to update, start `priorscope serve`, open the failed report and press **Retry** (papers already judged are kept). |
| The page only offers Sign in, there is no Create account | Normal: the sign-up form exists only until the first account is made, and this computer already has one (`priorscope list-users` shows which). Sign in with it. Forgot the password: `priorscope reset-password`. More people: the administrator adds them in Settings, or start with `priorscope serve --open-signup` so they can create their own. |
| "Unknown" account after reinstalling | Your data is in your user folder, not the project folder, so it survives reinstalling. `priorscope doctor` prints the exact folder. |
| `priorscope` is not recognised right after installing | Close the window and open a NEW one: the installer added the command to your PATH, and open windows do not see that. Still missing: run `uv tool update-shell`, then open a new window. |
| The page is blank | Reload with Ctrl+F5. Run `priorscope doctor`: the "Web interface" lines say whether the interface is built and whether Windows serves `.js` files correctly (0.1.4 fixes that itself). If the interface is not built, install Node.js and run `install.cmd` again. |
| Windows: "tasks.ps1 is not digitally signed" or "running scripts is disabled" | Do not run `.ps1` files directly. Use `install.cmd`, `tasks.cmd` and `start.cmd`, which bypass the check for that run. Also Unblock the zip before extracting (see SETUP.md) |
| Windows: `NativeCommandError` or red text mentioning `uv.exe` during install | That was a bug in an earlier `tasks.ps1` (version 0.1.2 and before). Download the newest zip, delete the `.venv` folder, and run `install.cmd` again |
| Windows: "uv was installed but this window cannot find it" | Close the window, open a new one, run `install.cmd` again |
| Windows: "web interface is not built and Node.js was not found" | `winget install OpenJS.NodeJS.LTS`, open a NEW window, run `install.cmd` again |
| Windows: `PRIORSCOPE_ADMIN_USER=alice : not recognized` | That line is for Linux/macOS. In PowerShell use `$env:PRIORSCOPE_ADMIN_USER="alice"` (see SETUP.md) |
| Page says the web interface is not built | Node.js was missing at install. Install Node 22, then `make build-ui` and `uv pip install --python .venv/bin/python --reinstall --no-deps .` (Windows: `.\tasks.cmd build-ui`, then rerun `install.cmd`) |
| `Port ... already in use` | Another program uses 8765. Use `serve --port 9000` or set `PRIORSCOPE_PORT` |
| Browser shows "Invalid host" | You opened the app by a name other than `127.0.0.1` or `localhost`. Use `http://127.0.0.1:8765` |
| Login locked | 5 failed logins in 15 minutes. Wait 15 minutes |
| Forgot admin password | Another admin can reset it; otherwise create a new admin with `priorscope create-admin` |
| "Could not reach the model" | Start Ollama (`ollama serve`), check the base URL on Models, run Check model |
| `HTTP 401` from a provider | Wrong or expired key. Re-enter it on Models, Edit |
| `HTTP 404` from a provider | Wrong base URL (many need `/v1` at the end) or wrong model name. Use Load list from provider |
| `HTTP 429` or "Rate limit or quota reached" | Free-tier limit. Priorscope already retried; wait, lower "papers to judge", pick another model, or use another provider |
| "kept rejecting the request parameters" | The server does not accept the OpenAI-style request. Check it really is OpenAI-compatible, or try the gateway's `/v1` address |
| Gateway on 127.0.0.1 shows a Remote warning | By design: gateways relay prompts onward, so they count as remote and are blocked in offline mode |
| Model replies are not valid JSON | Use a larger or instruction-tuned model; reasoning models are supported but small ones often fail the check |
| Many "quotes failed verification" | The model is too small or the paper text is abstract-only. Use a larger model; enable full text |
| Report confidence is low | Read the listed reasons: few papers, a source failed, abstracts only. Enable more sources or add keys |
| A source shows failed | Rate limit or outage. Retry later; reports note which sources answered |
| Experiments say sandbox unavailable | Run `make sandbox-install` (needs Node 20+ and internet). On Linux install `bubblewrap`. On Windows use WSL2 |
| Saved API keys stopped working after restore | The restore lacked the original `data/.env` secret. Re-enter the keys |
| `restore` refuses to run | The app is still running. Stop it first |
| Installer cannot fetch uv | Offline or blocked. Install uv from <https://docs.astral.sh/uv/> then rerun |

If something still fails, run with the data folder preserved and look at the Audit list on the Settings page; do not share `data/.env` when asking for help.
