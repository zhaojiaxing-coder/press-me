# Quickstart

从零跑起 press-me，并验证一条完整链路：建会话 → 提交回答（SSE）→ 结束 → 生成报告。

## 环境要求

| 依赖 | 版本 | 用途 |
|---|---|---|
| Python | 3.12+ | 后端与测试 |
| Docker | 任意近期版本 | 本地 PostgreSQL 16 + pgvector |
| Node | 22+ | 前端工作台（可跳过） |

## 1. 起服务

```bash
make pg-up      # docker 起 pgvector/pgvector:pg16（postgresql://pressme:pressme@localhost:5432）
make setup      # 建 .venv、安装依赖、灌 20 条示例题
make web        # 构建前端（需 Node 22+；跳过时首页显示构建提示页）
make serve      # http://localhost:8000
```

`make setup` 与 `make serve` 不需要 API Key。前端构建产物缺失时 `GET /` 返回构建提示页，API 不受影响。

## 2. 无 API Key 模式

默认 `PRESSME_LLM_PROVIDER=dashscope`，未配置 Key 时：

- 题库导入、检索、会话创建、结束与报告骨架都可运行；
- 评估轮会标 `evaluation_failed` 并以换题继续，**不会中断面试**；
- 报告仍会生成，但失败轮单列、不计均分。

要看到带分数的报告，二选一：

```bash
# A. 接真实模型
cp .env.example .env
# 编辑 .env：PRESSME_LLM_PROVIDER=dashscope + PRESSME_DASHSCOPE_API_KEY=...
# 或本地模型：PRESSME_LLM_PROVIDER=ollama

# B. 离线跑带评分的全流程用例（FakeLLM 出队固定 JSON，不联网）
.venv/bin/pytest tests/api/test_engine_api.py -q
```

## 3. 用 mock 跑完一轮面试并导出报告

### 方式 A：自动化（推荐，无网络无密钥）

```bash
make pg-up
.venv/bin/pytest tests/api/test_engine_api.py -q          # 建会话 / SSE / 结束 / 报告
.venv/bin/pytest tests/report -q                          # 报告聚合与 Markdown 渲染
```

`tests/api/test_engine_api.py::test_finish_then_report_is_available` 就是一条真实的端到端断言：创建会话 → 结束 → `GET /api/sessions/{id}/report` 返回 200，并把报告写入临时目录。

### 方式 B：手动 HTTP（mock provider）

```bash
# 终端 1
PRESSME_LLM_PROVIDER=mock make serve

# 终端 2
SID=$(curl -s -X POST http://localhost:8000/api/sessions \
  -H 'content-type: application/json' -d '{}' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')

# SSE：应依次看到 event: feedback → event: done → event: question
curl -N -X POST "http://localhost:8000/api/sessions/$SID/answer" \
  -H 'content-type: application/json' \
  -d '{"answer":"我在项目里用 Redis 做过幂等，key 用 clientMsgId。"}'

curl -s -X POST "http://localhost:8000/api/sessions/$SID/finish"
curl -s "http://localhost:8000/api/sessions/$SID/report"
```

报告 Markdown 默认落在 `data/reports/<session_id>.md`（`PRESSME_REPORT_DIR` 可覆盖），重生成时旧版归档到 `data/reports/history/`。

> mock provider 对未录制的输入返回 `{"status":"ok"}`，会被判为不可解析，因此这轮回答会标 `evaluation_failed`。这条路径用于验证链路，不用于评估质量；带分数的离线验证用方式 A。

## 成功判据

- `curl -s http://localhost:8000/api/health` 返回 200；
- `POST /api/sessions` 返回带 `id` 的会话；
- 提交回答的 SSE 按 `feedback → done → question` 顺序返回；
- `POST /api/sessions/{id}/finish` 返回 `{"state":"finished"}`；
- `GET /api/sessions/{id}/report` 返回 200，含 `total` / `dimensions`；
- `data/reports/<id>.md` 存在。

## 排错

| 现象 | 处理 |
|---|---|
| pytest 退出码 2，提示需要 PostgreSQL + pgvector | 先 `make pg-up`；测试库 `pressme_test` 由 conftest 自动创建 |
| 5432 端口被占用 | 停掉本机其他 PostgreSQL，或改 `PRESSME_DB_URL` / `PRESSME_TEST_DB_URL` |
| `GET /` 只有构建提示页 | 执行 `make web`（需 Node 22+），或只用 API |
| 结构变更后启动报错 | 执行 `make reset-db`（不做历史数据迁移） |
| 想看带分数的报告但没有 Key | 用方式 A 的 pytest，或配置真实 provider |

完整命令与检查入口见 [Makefile](../Makefile) 与 [CONTRIBUTING.md](../CONTRIBUTING.md)。
