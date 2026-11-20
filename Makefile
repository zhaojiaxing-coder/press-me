.PHONY: setup test lint serve web web-dev web-check clean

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

# 前端（需 Node 22+）；未构建时 `GET /` 返回构建提示页
web:
	cd frontend && npm ci && npm run build

web-dev:
	cd frontend && npm run dev

web-check:
	cd frontend && npm run type-check

clean:
	rm -rf .venv .mypy_cache .ruff_cache .pytest_cache
	rm -rf frontend/node_modules frontend/dist src/pressme/web/dist
	find . -name __pycache__ -type d -exec rm -rf {} +
