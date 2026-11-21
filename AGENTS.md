# AGENTS.md · press-me

## Commands

```bash
# 环境
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python scripts/seed_samples.py          # 灌 20 条示例题

# 测试（全离线：LLM 走 mock provider，嵌入走确定性 mock，无网络无密钥）
.venv/bin/pytest -q                               # 全量（用例随实现增长）
.venv/bin/pytest tests/<file>.py -q               # 单文件
.venv/bin/pytest -k follow_up_limit -q            # 单个用例

# 检查（提交前必须全过；CI 与本地共用同一条）
make ci                                           # ruff + mypy + pytest + vue-tsc + vitest + wheel
.venv/bin/ruff check src tests
.venv/bin/mypy src                                # strict 配置在 pyproject.toml

# 数据库（唯一支持 PostgreSQL + pgvector；测试用独立库 pressme_test）
make pg-up                                        # docker 拉起 pgvector/pgvector:pg16
make reset-db                                     # 重建 schema + 灌示例题

# 向量通道的两条证据（改索引参数 / 改检索前先跑，别凭印象）
make bench-vector                                 # 1 万条延迟：HNSW vs 顺序扫描
make bench-recall                                 # 召回：ANN vs 精确，含 1% 选择性过滤

# 语料导入（CLI 的唯一职责：文件系统批量；其余操作走 HTTP 与前端）
.venv/bin/pressme import tests/fixtures/    # 文件或目录（递归），按 content_hash 去重

# 运行
.venv/bin/uvicorn pressme.api.main:app --reload --port 8000

# 前端（需 Node 22+；不动前端可跳过）
cd frontend && npm ci && npm run build    # 产物 → src/pressme/web/dist/
cd frontend && npm run dev                # Vite :5173，/api 代理到 :8000
cd frontend && npm run type-check         # vue-tsc --noEmit
cd frontend && npm test                   # vitest（SSE、输入判定、画像 JSON、组件渲染）
```

## Tech stack

Python 3.12 · FastAPI + SSE · SQLAlchemy 2.0 + PostgreSQL 16 / pgvector（HNSW）· DashScope Qwen + text-embedding-v3（可切 Ollama）· pytest + 录放 mock · Vue 3 + Vite + TypeScript 单页（Pinia / Router / ECharts，不引组件库）

所有回复使用中文。

## 行为契约

现行规格：`openspec/specs/`（7 能力，SHALL/WHEN-THEN 写法）。动手前读对应能力规格与 `docs/architecture.md` 的扩展点表。规格阶段已完成，实现顺序：question-bank（存储与嵌入已落地：PostgreSQL 16 + pgvector 单栈、EmbeddingProvider 三实现、异步嵌入入口；三通道已齐：URL 走 robots + 超时 + 同域延迟，飞书走 `update_time` 增量 + 缺失归档）→ llm-provider（协议 + DashScope/Ollama/录放 mock 已落地）→ interview-engine → resume-profile（PDF 解析与人工校正已落地，剩选题信号接入）→ report → web-ui。骨架与目标形态的差距清单见 `docs/architecture.md` §6。

## 代码放置（架构速查）

域优先能力包 + 共享 seam + api 组合根；依赖单向：`api/cli → 能力（bank/engine/report/profile）→ llm/embedding/core`。完整树与数据流见 `docs/architecture.md` §1/§4，扩展点契约见 `openspec/project.md`。

| 要写什么 | 放哪 |
|---|---|
| HTTP 端点 / 出入参 | 归属能力 `router.py` / `schemas.py`；跨域运行期口径 → `api/meta.py` |
| 业务编排 | 能力 `service.py`；跨域只调对方 service 公开函数 |
| 表 / 列 | 能力 `models.py`（Base 在 `core/db.py`；组合根 import 全部域 models 后再 `init_db`）|
| 语料来源 / 检索通道 | `bank/ingest/` / `bank/retrieve/` + 注册表 |
| LLM / 嵌入供应商 | `llm/` / `embedding/` + 注册表 |
| 策略 / 面试类型 / 报告格式 | `engine/strategies|types/` / `report/renderers/` + 注册表 |
| 配置 / DB / 跨域契约 | `core/`（绝不 import 能力）|
| 前端视图 | `frontend/src/views/` + `router.ts` 一行路由 |

判据：跨域禁 import 对方 models/内部模块——协议签名强制的边登记在 `tests/test_structure.py` 白名单，新增前先问能否走 service 窄视图；不预建空包空文件，包随能力生长。

## 测试纪律

- 快：全离线（mock provider + 本地 PG 测试库 `pressme_test`，`temp_db` 每用例 TRUNCATE），禁外网 / 密钥 / `time.sleep` / 真实子进程；单用例 <1s、全套件 <30s（2026-11-21 实测：pytest 100 用例 1.5s，vitest 28 用例 0.8s）。超时先怀疑挂起，不是机器慢。
- 精简：一用例一契约；同契约不铺重复用例（参数化优先于复制）；断言打公开接口（HTTP / 服务函数 / 纯函数），不测私有细节；建库 / 客户端样板进 conftest fixture。删冗余用例与加用例同等正当，用例数不是业绩。
- 守卫：兜底规则各一条用例（见 ✅ Always）；`tests/test_structure.py` 守护依赖方向，改结构后重跑变异验证（种违规 import → 必须翻红）。

## ✅ Always

- 新功能先在 `openspec/changes/` 建变更（proposal → specs → tasks），规格 review 通过再写码
- 新增能力走扩展点：新文件 + 注册表登记。`session.py` / `grader.py` 出现具体业务细节（选题规则、维度名、供应商 import）即架构退化
- 兜底规则各配至少一个单测：追问上限（跟随 `PRESSME_MAX_FOLLOWUP_DEPTH`，默认 3）、主问题上限（`PRESSME_MAX_QUESTIONS`，追问不计入）、`evaluation_failed` 不中断且不计均分、会话内不重题、题库耗尽收尾、`excluded` 题不召回
- 前端只渲染 API 下发的口径：均分、总分、强弱项阈值不得在前端重算；新视图 = `views/` 一个 `.vue` + `router.ts` 一行路由
- CLI 不是第二套界面：只保留文件系统批量导入（`pressme import`）。新增能力只接 HTTP + 前端，不再往 CLI 加命令
- 结构变更是破坏性变更：各域 `models.py` 改列/唯一键后，旧库不做迁移（视为脏数据），执行 `make reset-db` 重建。启动时 `init_db()` 会校验关键列并给出该指示
- 提交前 `make ci` 全绿。用例门槛分级：现阶段为 smoke（`/api/health` 200 + `content_hash` 拼接规范）；引擎与检索落地后，上述 6 条兜底规则各配用例，缺一即视为该能力未完成。只 `git add <明确路径>`，提交后 `git status` 确认清零

## ⚠️ Ask first

- 修改 `openspec/specs/` 下的现行规格
- 向 `pyproject.toml` 添加第三方依赖
- 引入 Pinia / Router / ECharts 之外的前端运行时依赖
- 改动 `.gitignore` 的语料排除规则

## 🚫 Never

- 简历原文、飞书同步原文、外部题库抓取内容、`data/*.db` 进入 git —— 版权与隐私红线，没有例外
- 简历解析调用任何云端 API（只本地 pypdf 提取）
- 引擎层 import 任何 LLM SDK（只经 `llm/base.py` 的 `LLMProvider` 协议）
- `frontend/node_modules/`、`frontend/dist/`、`src/pressme/web/dist/` 进 git（产物可重建，只会制造 diff 噪声）
- 在浏览器侧存放供应商密钥，或让前端直连 DashScope/Ollama
- `git add -A` / `git add .`
- 密钥写进仓库（`PRESSME_DASHSCOPE_API_KEY` 等一律走 `.env`，`.env.example` 是唯一文档）
