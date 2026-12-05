# Operations

| Task | Linux / macOS | Windows |
|---|---|---|
| Start | `make serve` | `.\tasks.cmd serve` |
| Diagnose | `make doctor` | `.\tasks.cmd doctor` |
| Backup | `make backup OUT=b.zip` | `.\tasks.cmd backup` |
| Restore | `make restore FILE=b.zip` | `.\tasks.cmd restore b.zip` |
| Sandbox | `make sandbox-install` | `.\tasks.cmd sandbox-install` |
| Uninstall | `priorscope uninstall [--purge]` | same |

Data lives in your user application-data folder (`priorscope doctor` prints the exact path), or in `--data` / `PRIORSCOPE_DATA`. An existing `./data` folder from an older install keeps being used. Settings can be overridden with `PRIORSCOPE_HOST`, `_PORT`, `_OFFLINE`, `_MULTI_USER`, `_CONTACT_EMAIL`, `_ALLOW_PRIVATE_URLS`.

`restore` refuses to run while the app is up and saves a pre-restore zip first. There is no `upgrade` command: back up, replace the program folder, run `doctor`, start.

Sandbox: needs Node.js 20+ (22 LTS recommended) and `sandbox-install` (internet). Run `doctor` to see whether an OS network block was found; if not, experiments stay disabled and notebooks are generated without results.
