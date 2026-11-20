# AGENTS.md · press-me

## Commands

```bash
# 环境
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python scripts/seed_samples.py          # 灌 20 条示例题

# 测试（全离线：LLM 走 mock provider，嵌入走确定性 mock，无网络无密钥）
.venv/bin/pytest -q                               # 全量（当前仅 conftest，用例随实现产出）
.venv/bin/pytest tests/<file>.py -q               # 单文件
.venv/bin/pytest -k follow_up_limit -q            # 单个用例

# 检查（提交前必须全过）
.venv/bin/ruff check src tests
.venv/bin/mypy src                                # strict 配置在 pyproject.toml

# 运行
.venv/bin/uvicorn pressme.api.main:app --reload --port 8000
```

## Tech stack

Python 3.12 · FastAPI + SSE · SQLAlchemy 2.0 + PostgreSQL/pgvector · DashScope Qwen + text-embedding-v3（可切 Ollama）· pytest + 录放 mock · 原生 JS 单页前端（零构建链）

所有回复使用中文。

## 行为契约

现行规格：`openspec/specs/`（6 能力，SHALL/WHEN-THEN 写法）。动手前读对应能力规格与 `docs/architecture.md` 的扩展点表。规格阶段已完成，实现顺序：question-bank（含 SQLite → PostgreSQL/pgvector 存储迁移）→ llm-provider → embedding-provider → interview-engine → resume-profile → report。骨架与目标形态的差距清单见 `docs/architecture.md` §6。

## ✅ Always

- 新功能先在 `openspec/changes/` 建变更（proposal → specs → tasks），规格 review 通过再写码
- 新增能力走扩展点：新文件 + 注册表登记。`session.py` / `grader.py` 出现具体业务细节（选题规则、维度名、供应商 import）即架构退化
- 兜底规则各配至少一个单测：追问 ≤3 层、主问题上限 12（追问不计入）、`evaluation_failed` 不中断且不计均分、会话内不重题、题库耗尽收尾、`excluded` 题不召回
- 提交前 `ruff` + `mypy` + `pytest` 全绿；只 `git add <明确路径>`，提交后 `git status` 确认清零

## ⚠️ Ask first

- 修改 `openspec/specs/` 下的现行规格
- 向 `pyproject.toml` 添加第三方依赖
- 改动 `.gitignore` 的语料排除规则

## 🚫 Never

- 简历原文、飞书同步原文、外部题库抓取内容、`data/*.db` 进入 git —— 版权与隐私红线，没有例外
- 简历解析调用任何云端 API（只本地 pypdf 提取）
- 引擎层 import 任何 LLM SDK（只经 `llm/base.py` 的 `LLMProvider` 协议）
- `git add -A` / `git add .`
- 密钥写进仓库（`PRESSME_DASHSCOPE_API_KEY` 等一律走 `.env`，`.env.example` 是唯一文档）
