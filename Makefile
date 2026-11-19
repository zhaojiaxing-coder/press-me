.PHONY: setup test lint serve clean

setup:
	python3.12 -m venv .venv
	.venv/bin/pip install -e ".[dev]"
	.venv/bin/python scripts/seed_samples.py

test:
	.venv/bin/pytest -q

lint:
	.venv/bin/ruff check src tests
	.venv/bin/mypy src

serve:
	.venv/bin/uvicorn pressme.api.main:app --reload --port 8000

clean:
	rm -rf .venv .mypy_cache .ruff_cache .pytest_cache
	find . -name __pycache__ -type d -exec rm -rf {} +
