# 阶段一：构建前端（产物是纯静态，运行镜像不含 Node）
FROM node:22-slim AS web

WORKDIR /web

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build -- --outDir /out --emptyOutDir

# 阶段二：运行时
FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY scripts ./scripts
COPY config ./config
COPY data/samples ./data/samples
COPY --from=web /out ./src/pressme/web/dist

RUN pip install --no-cache-dir . && python scripts/seed_samples.py

ENV PRESSME_DB_PATH=/data/pressme.db
VOLUME ["/data"]

EXPOSE 8000

# 容器内必须监听 0.0.0.0 才能被端口映射；暴露面由 compose 的 127.0.0.1:8000:8000 收敛
CMD ["uvicorn", "pressme.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
