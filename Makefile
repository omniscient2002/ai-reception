.PHONY: up down migrate seed test test-unit test-db test-integration test-api \
        test-concurrency lint typecheck simulate eval
PYTHON := $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)
up:            ; docker compose up -d postgres redis
down:          ; docker compose down
migrate:       ; PYTHONPATH=src $(PYTHON) -m alembic -c db/alembic.ini upgrade head
seed:          ; PYTHONPATH=src $(PYTHON) scripts/seed_demo.py
cleanup-calls: ; PYTHONPATH=src $(PYTHON) scripts/cleanup_stuck_calls.py
test:          ; PYTHONPATH=src $(PYTHON) -m pytest -q
test-unit:     ; PYTHONPATH=src $(PYTHON) -m pytest -q tests/unit
test-db:       ; PYTHONPATH=src $(PYTHON) -m pytest -q tests/db
test-integration: ; PYTHONPATH=src $(PYTHON) -m pytest -q tests/integration
test-api:      ; PYTHONPATH=src $(PYTHON) -m pytest -q tests/api
test-concurrency: ; PYTHONPATH=src $(PYTHON) -m pytest -q tests/concurrency -s
lint:          ; $(PYTHON) -m ruff check src tests scripts
typecheck:     ; $(PYTHON) -m mypy --strict src
simulate:      ; PYTHONPATH=src $(PYTHON) scripts/simulate_vapi_call.py
eval:          ; PYTHONPATH=src $(PYTHON) evals/runner.py
lang:          ; PYTHONPATH=src $(PYTHON) scripts/test_language.py
