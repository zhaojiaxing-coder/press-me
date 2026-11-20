.PHONY: setup test lint pg-up pg-down serve web web-dev web-check web-test wheel-check bench-recall bench-vector ci reset-db clean

setup:
	python3.12 -m venv .venv
	.venv/bin/pip install -e ".[dev]"
	.venv/bin/python scripts/seed_samples.py

test:
	.venv/bin/pytest -q

lint:
	.venv/bin/ruff check src tests
	.venv/bin/mypy src

# PostgreSQL + pgvector（唯一支持的存储）。不依赖 compose 插件：
# 已存在同名容器则 start，否则 run；随后阻塞到 pg_isready 通过。
PG_CONTAINER ?= pressme-pg
pg-up:
	@docker start $(PG_CONTAINER) >/dev/null 2>&1 || docker run -d --name $(PG_CONTAINER) \
		-e POSTGRES_USER=pressme -e POSTGRES_PASSWORD=pressme -e POSTGRES_DB=pressme \
		-p 127.0.0.1:5432:5432 pgvector/pgvector:pg16 >/dev/null
	@printf "等待 PostgreSQL 就绪"; \
	while ! docker exec $(PG_CONTAINER) pg_isready -U pressme -d pressme >/dev/null 2>&1; do \
		printf "."; sleep 1; \
	done; echo " ok"

pg-down:
	docker stop $(PG_CONTAINER) >/dev/null

serve:
	.venv/bin/uvicorn pressme.api.main:app --reload --port 8000

# 结构变更即破坏性变更：不做历史数据迁移，整库重建（见 AGENTS）
reset-db:
	.venv/bin/python -c "from pressme.core.db import reset_schema; reset_schema(); print('schema 已重建')"
	.venv/bin/python scripts/seed_samples.py

# 前端（需 Node 22+）；未构建时 `GET /` 返回构建提示页
web:
	cd frontend && npm ci && npm run build

web-dev:
	cd frontend && npm run dev

web-check:
	cd frontend && npm run type-check

web-test:
	cd frontend && npm test

# 打包自检：wheel 必须带上默认 rubric 等资源（仓库内测试看不出这个缺口）
wheel-check:
	.venv/bin/python scripts/check_wheel.py

# 向量通道的两条证据：延迟（1 万条量级）与召回（ANN vs 精确，含过滤场景）
bench-vector:
	.venv/bin/python scripts/bench_vector.py

bench-recall:
	.venv/bin/python scripts/bench_hnsw_recall.py

# 提交前全绿：后端 + 前端 + 打包。CI 与本地共用同一条命令
ci: lint test web-check web-test wheel-check
	@echo "全部通过：ruff / mypy / pytest / vue-tsc / vitest / wheel"

clean:
	rm -rf .venv .mypy_cache .ruff_cache .pytest_cache
	rm -rf frontend/node_modules frontend/dist src/pressme/web/dist
	find . -name __pycache__ -type d -exec rm -rf {} +
