# Configuration

Order of precedence: environment variables beginning `PRIORSCOPE_` > `data/.env` > defaults. The first start generates a secret key in `data/.env` (owner-only permissions).

| Variable | Default | Meaning |
|---|---|---|
| `PRIORSCOPE_OPEN_SIGNUP` | `0` | `1` lets anyone who can reach the app create a normal (never admin) account on the sign-in page. Same as `priorscope serve --open-signup`. Leave off unless you trust everyone who can open the page. |
| `PRIORSCOPE_DATA` | your user folder (Windows `%LOCALAPPDATA%\Priorscope`, macOS `~/Library/Application Support/Priorscope`, Linux `~/.local/share/priorscope`); an existing `./data` from an older install is still used | Data folder (database, `.env`, sandbox runtime) |
| `PRIORSCOPE_HOST` | `127.0.0.1` | Bind address. Changing it exposes the app; not recommended |
| `PRIORSCOPE_PORT` | `8765` | Port |
| `PRIORSCOPE_SECRET_KEY` | generated | Encrypts saved API keys. **Back it up**; losing it makes saved keys unreadable |
| `PRIORSCOPE_OFFLINE` | `0` | `1` blocks every non-local provider and online search |
| `PRIORSCOPE_MULTI_USER` | `0` | `1` is for shared machines; turns private-URL provider addresses off by default |
| `PRIORSCOPE_ALLOW_PRIVATE_URLS` | `1` (`0` if multi-user) | Whether provider URLs may point to private/loopback addresses |
| `PRIORSCOPE_CONTACT_EMAIL` | empty | Sent to Crossref for the polite pool |
| `PRIORSCOPE_ADMIN_USER`, `PRIORSCOPE_ADMIN_PASSWORD` | unset | Used by the installer to create the first admin |

Command-line options: `priorscope --data DIR <serve|create-admin|doctor|backup|restore|sandbox-install|uninstall>`; `serve` accepts `--host` and `--port`.

Per-user settings (theme, enabled sources, API keys, embedding profile, privacy mode) are stored in the database and edited in the UI.
