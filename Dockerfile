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

# 不在构建期 seed：构建期写的是 /app/data，运行期读的是 /data 卷，会得到空库
# 索引与超时可覆盖：国内网络直连 PyPI 常超时，构建时传
#   --build-arg PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ARG PIP_INDEX_URL=https://pypi.org/simple
ARG PIP_TIMEOUT=120
RUN pip install --no-cache-dir --timeout "${PIP_TIMEOUT}" -i "${PIP_INDEX_URL}" .

EXPOSE 8000

# 容器内必须监听 0.0.0.0 才能被端口映射；暴露面由 compose 的 127.0.0.1:8000:8000 收敛
# 启动时 seed（幂等）；数据库由 compose 的 healthcheck 保证已就绪
CMD ["sh", "-c", "python scripts/seed_samples.py && exec uvicorn pressme.api.main:app --host 0.0.0.0 --port 8000"]
