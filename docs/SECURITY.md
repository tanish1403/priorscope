# Privacy and security model

**Accounts.** Argon2id hashes; server-side sessions (token stored hashed, new token on each login); CSRF token on every unsafe request; Origin check; login throttling (5 failures per 15 minutes); constant-time decoy hash against user enumeration. The first admin is created by `priorscope create-admin` or the setup screen when no users exist.

**Isolation between users.** Every project route resolves its project through one shared check that returns 404 for other users' projects. `test_access.py` inventories all routes and fails if a project route lacks a cross-user test.

**Network.** Binds to `127.0.0.1`; TrustedHost middleware blocks DNS rebinding; CSP `default-src 'self'`, frame denial, no referrer. Provider URLs pass an SSRF guard (private addresses are allowed by default for single-user local use and off in multi-user mode).

**Gateways.** OmniRoute, FreeLLMAPI, OpenRouter, Hugging Face's router, LiteLLM and similar relay prompts to other companies' models. They are treated as remote even on 127.0.0.1, with a warning, and are blocked in offline mode. Extra request headers are limited to five non-secret headers and can never override the key.

**Privacy modes.** Offline (nothing leaves except calls to a local model), local model with online search (only queries leave), remote model (idea and excerpts go to the provider). Verified at API level with a mock transport, not by a network-level capture.

**Prompt injection.** Paper text is wrapped and neutralised, the judge has no tools, output must match a schema, and every quote is verified against stored text.

**Generated code.** Runs only in the sandbox (Pyodide under Node's permission model, behind an OS-level network block that a startup probe must prove). Time and memory limits; data is read-only. Tests cover fetch, host file read, writes to /data, infinite loops and memory hogs. No claim is made about unknown escapes.

**Your data.** Project export/import (zip, versioned), `DELETE /api/me/data`, audit log, `priorscope backup` (contains your secret key; keep it private).


## Self-service sign-up

Off by default. `--open-signup` / `PRIORSCOPE_OPEN_SIGNUP=1` lets anyone who can reach the page create a normal account (never an administrator, and it cannot appear while there is no administrator). Accounts stay isolated from each other. Do not turn it on for an app exposed to the internet.
