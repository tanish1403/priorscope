# Contributing

```bash
./install.sh --no-start        # sets up .venv and builds the UI
make test                      # backend tests (sandbox tests skip without the sandbox)
make smoke                     # end-to-end server check
cd frontend && npm run dev     # UI dev server (proxy to a running backend)
python scripts/ui_e2e.py       # browser test with axe accessibility checks (needs Playwright)
make license-audit             # refuses copyleft dependencies
```

Rules that keep the project honest:

1. Code computes every number shown to users. The model never does.
2. A quote is shown only if it was verified against stored text.
3. Paper text is untrusted. The judge never gets tools.
4. Every project route uses the shared access check and has a cross-user test.
5. Generated code runs only in the sandbox.
6. Only permissive-licence dependencies. No AGPL (so no PyMuPDF).
7. Use `pathlib`, argument-list subprocesses, and LF line endings so all three OSes work.
8. Do not claim novelty is proven, in code, UI or docs.

Open an issue before large changes. Update `CHANGELOG.md` and the docs with your change.
