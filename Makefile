# Same targets as tasks.ps1 (Windows without make: .\tasks.ps1 <target>). The UI targets need Node 22.22.3+, 24.15+ or 26+ on PATH.
# The venv's python is in Scripts/ on Windows and in bin/ elsewhere.
PY = $(or $(firstword $(wildcard .venv/bin/python .venv/Scripts/python)),.venv/bin/python)
SYSTEM_PYTHON = $(shell command -v python3 || command -v python)

# make test-backend A=core  |  make test-impact F=app/sheets.py  |  make test-frontend N=dashboard
.PHONY: setup test test-backend test-impact test-frontend test-real build-ui run dev-api dev-ui fixtures

setup:
	$(SYSTEM_PYTHON) -m venv .venv
	$(PY) -m pip install -r backend/requirements-dev.txt
	npm --prefix frontend install

test: test-backend test-frontend

test-backend:
	cd backend && ../$(PY) -m pytest -q $(if $(A),$(if $(wildcard backend/tests/$(A)/.),tests/$(A),$(A)))

test-impact:
	cd backend && ../$(PY) -m tests.impact --run $(F)

test-frontend:
	npm --prefix frontend test $(if $(N),-- --include=**/$(N)*.spec.ts)

test-real:
	cd backend && ../$(PY) -m pytest -q -m real

build-ui:
	npm --prefix frontend run build

# Builds the UI, then serves it and the API on :8000 (FINTRACK_PORT changes the port).
run: build-ui
	cd backend && ../$(PY) -m app

dev-api:
	cd backend && ../$(PY) -m app

dev-ui:
	npm --prefix frontend start

fixtures:
	cd backend && ../$(PY) -m tests.fixtures.make
