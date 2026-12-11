# Contributing to press-me

感谢你考虑参与 press-me。这是一个单人本地工具：后端 FastAPI + PostgreSQL/pgvector，前端 Vue 3，面试与报告链路已经打通。贡献前请先读 `openspec/specs/`（现行行为契约）和 `docs/architecture.md`（分层与扩展点）。

## 环境准备

需要 Python 3.12、Node 22+（仅前端）、Docker（本地 PostgreSQL 16 + pgvector）。

```bash
make pg-up      # 起 PostgreSQL 16 + pgvector
make setup      # 建 .venv、安装依赖、灌 20 条示例题
make web        # 构建前端工作台（可选，跳过时首页显示构建提示页）
make serve      # http://localhost:8000
```

测试与检查全离线：LLM 走录放 mock，嵌入走确定性 mock，不需要 API Key，不访问外网。

## 提交前检查

```bash
make ci         # ruff + mypy --strict + pytest + vue-tsc + vitest + wheel
```

CI 与本地共用这一条命令。提交前请确认全绿；如果某个阶段无法执行，请在 PR 里说明具体阶段与原因，而不是跳过。

## 代码放置

依赖方向是单向的：`api/cli → 能力（bank/engine/report/profile）→ llm/embedding/core`。

| 要写什么 | 放哪 |
|---|---|
| HTTP 端点 / 出入参 | 归属能力 `router.py` / `schemas.py` |
| 业务编排 | 能力 `service.py`；跨域只调对方 service 公开函数 |
| 表 / 列 | 能力 `models.py` |
| 语料来源 / 检索通道 | `bank/ingest/` / `bank/retrieve/` + 注册表 |
| LLM / 嵌入供应商 | `llm/` / `embedding/` + 注册表 |
| 策略 / 面试类型 / 报告格式 | `engine/strategies|types/` / `report/renderers/` + 注册表 |
| 前端视图 | `frontend/src/views/` + `router.ts` 一行路由 |

新增能力走扩展点：新文件 + 注册表登记；不要往核心引擎里塞具体业务细节。跨域禁止 import 对方 `models` 或内部模块，依赖方向由 `tests/test_structure.py` 守护。

## 新增能力

1. 在 `openspec/changes/` 建变更（proposal → specs → tasks）；
2. 规格 review 通过后再写代码；
3. 兜底规则各配至少一个单测（追问上限、主问题上限、`evaluation_failed` 不中断、会话内不重题、题库耗尽收尾、`excluded` 不召回）。

## 提交 PR

- 从 `main` 拉分支，一个 PR 聚焦一件事；
- 提交信息沿用仓库风格：`<type>(可选 scope): 中文摘要`，正文说明为什么改；
- 只 `git add <明确路径>`，不要 `git add -A`；
- PR 描述写清：改动、验证命令与结果、对使用者/维护者的影响。

## 红线

- **语料与密钥不进仓库**：简历原文、飞书同步原文、第三方题库抓取内容、`.env`、API Key、`data/*.db` 一律本地存放；
- 简历解析只做本地 pypdf 提取，不调用云端 API；
- 引擎层不 import 任何 LLM SDK，只经 `llm/base.py` 的 `LLMProvider` 协议；
- 结构变更是破坏性变更：改列/唯一键后不做迁移，执行 `make reset-db`。

## 安全问题

不要开公开 issue 讨论漏洞，请按 [SECURITY.md](SECURITY.md) 私下报告。
