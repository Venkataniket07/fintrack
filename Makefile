# Same targets as tasks.ps1 except run and build-ui (Windows without make: .\tasks.ps1 <target>)
PY = .venv/Scripts/python

# make test-backend A=core  |  make test-impact F=app/sheets.py  |  make test-frontend N=dashboard
.PHONY: setup test test-backend test-impact test-frontend test-real dev-api dev-ui fixtures

setup:
	python -m venv .venv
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

dev-api:
	cd backend && ../$(PY) -m app

dev-ui:
	npm --prefix frontend start

fixtures:
	cd backend && ../$(PY) -m tests.fixtures.make
