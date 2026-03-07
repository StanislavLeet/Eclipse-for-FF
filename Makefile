.PHONY: run test test-unit test-integration test-rules test-frontend test-cov migrate lint install dev-install

run:
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

test:
	venv/bin/pytest

test-unit:
	venv/bin/pytest -m unit -v

test-integration:
	venv/bin/pytest -m integration -v

test-rules:
	venv/bin/pytest -m rules -v

test-frontend:
	venv/bin/pytest -m frontend -v

test-cov:
	venv/bin/pytest --cov=app --cov-report=term-missing

migrate:
	venv/bin/alembic upgrade head

migrate-down:
	venv/bin/alembic downgrade -1

lint:
	venv/bin/ruff check .

lint-fix:
	venv/bin/ruff check --fix .

install:
	pip install -r requirements.txt

dev-install:
	pip install -r requirements.txt -r requirements-dev.txt

dev-db:
	createdb eclipse_game 2>/dev/null || echo "DB already exists"
