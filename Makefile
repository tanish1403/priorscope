# Unix task runner (same tasks as tasks.ps1).  `make help` lists them.
# End users only need:  ./install.sh  and then  priorscope serve
PY ?= .venv/bin/python
CLI = priorscope

.PHONY: help install serve dev-install dev test smoke doctor backup restore build-ui license-audit sandbox-install
help:
	@echo "Tasks: install serve doctor backup restore sandbox-install build-ui | developers: dev-install dev test smoke license-audit"
install:            ; ./install.sh
serve:              ; $(CLI) serve
doctor:             ; $(CLI) doctor
backup:             ; $(CLI) backup $(if $(OUT),--out $(OUT),)
restore:            ; $(CLI) restore $(FILE)
sandbox-install:    ; $(CLI) sandbox-install
build-ui:           ; cd frontend && npm ci --no-audit --no-fund && npm run build
dev-install:        ; uv venv --python 3.12 .venv && uv pip install --python $(PY) -e ".[dev]" pytest-asyncio
dev:                ; PYTHONPATH=backend $(PY) -m priorscope.cli serve
test:               ; PYTHONPATH=backend $(PY) -m pytest -q
smoke:              ; PYTHONPATH=backend $(PY) scripts/smoke.py
license-audit:      ; $(PY) scripts/license_audit.py
