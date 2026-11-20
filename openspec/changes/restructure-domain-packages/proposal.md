# restructure-domain-packages · 提案

## 要解决的问题

当前 `src/pressme/` 根目录混用三种组织轴：能力包（`ingest/` `retrieve/` `llm/` `engine/`）、扁平域服务（`bank.py`，323 行，全仓最大文件）、扁平基础设施（`db/config/models/hashing/rubric`）。看根目录分不清「哪个是业务能力、哪个是工具」。engine / report / profile 能力落地时，`api/routes.py`（293 行，所有域的 schema + 端点）与 `models.py`（148 行，全部 6 张表）两个单体还会翻倍。

结构与自己的扩展点表矛盾：project.md #7 承诺「FastAPI router 按能力拆分」，architecture §4 目标树却画着单个 `api/routes.py`；#6 写「repository 模式」但从未实现；bank 服务在目标树里没有位置；report 渲染器放在 `engine/report/`，而 report 是独立能力规格（有自己的 HTTP 端点与前端视图），命名撞车。

`ingest/` 与 `retrieve/` 只服务题库却摆在全局根目录。engine 落地后很容易直接 `import retrieve.bm25` 抄近路——跨域掏内脏，正是主流 FastAPI 实践明确反对的（"Features don't reach into each other's guts"）。

## 影响的能力

| 能力 | 影响 |
|---|---|
| question-bank | 无 Requirement 语义变化；`bank.py` → `bank/` 包（service/jobs/schemas/router/models），`ingest/` `retrieve/` 搬入成为内部实现 |
| interview-engine | 无语义变化；`engine/` 补 router/schemas/service/models/session/grader/rubric；strategies/types 不动 |
| report | 无语义变化；升为与 engine 平级的能力包，渲染器自 `engine/report/` 搬出至 `report/renderers/` |
| resume-profile | 无语义变化；`profile/` 包随能力落地创建（不预建空壳） |
| llm-provider / embedding-provider | 无语义变化；`llm/` 不动，`embedding/` 随 provider 落地建包 |
| web-ui | 无语义变化；前端结构不动 |

非规格文档改动：project.md 扩展点表 #2/#6/#7/#8 位置与措辞、architecture §4 目标树、AGENTS 依赖方向规则、todo 指针项（本轮已落，实施时复核）。

## 方案

域优先能力包 + 共享 seam + api 组合根。目标树已更新至 architecture §4，要点：

```
src/pressme/
├── core/          # config / db(Base+session_scope+init_db) / hashing —— 被能力 import，绝不反向
├── llm/           # seam：LLMProvider（不动）
├── embedding/     # seam：EmbeddingProvider（随实现建包）
├── bank/          # router / schemas / service / jobs / models + ingest/ + retrieve/
├── engine/        # router / schemas / service / models / session / grader / rubric + strategies/ + types/
├── report/        # router / schemas / service / models + renderers/（与 engine 平级）
├── profile/       # 落地时建包
├── api/           # 组合根：main(装配+lifespan) / meta(health+meta) / web(SPA 挂载)
├── cli.py         # 薄适配器 → bank.service
└── web/dist/      # 前端产物挂载点（不动）
```

**依赖方向（单向）**：`api/cli → 各能力 → llm/embedding/core`。跨域只走对方 service 的公开函数（engine 选题调 `bank.service.search`；report 读 engine 暴露的窄视图读接口），禁止 import 对方的 models/内部模块。建表注册由各域 models 随 router 被 import 完成，组合根挂 router 时自然集齐，core 不需要反向 import 能力。

三个关键取舍：

1. **不加 repository 层**：千题量级下「service → repository → session」中间层的接口与实现一样复杂，是浅模块——删掉它复杂度不会扩散到调用方，只会消失。seam 留在 service 接口上，测试经它进出。扩展点 #6 措辞改为如实的「SQLAlchemy + session_scope，换连接串即换后端」。
2. **report 与 engine 平级**：report 有独立规格/端点/视图，是能力而非引擎附件；渲染器搬去 `report/renderers/`，消除 `engine/report` 命名撞车。
3. **不预建空包**：profile/ 等落地时再建，结构规则先写进文档，包随能力生长。

分期执行（每期独立可交付、可回滚，验证走 `make ci`）：

- **P1**：core/ 抽取 + api 组合根拆分 + models 按域拆（纯搬运 + import 改写）
- **P2**：bank 域包（含 ingest/retrieve 搬入，tests 随域分组）
- **P3**：report/renderers 搬出；engine/profile 包随能力落地成型

新增 `tests/test_structure.py` import 方向守护（AST 扫描），配变异验证。

## 被否的替代方案

| 方案 | 否决理由 |
|---|---|
| 层优先（顶层 api/services/models 技术分层） | 一个能力撒到四处，locality 差；campus-errand 2026-09 试过顶层技术分层后整体回滚到业务模块 |
| 只拆 routes.py / models.py 两个单体 | 三种组织轴混用的根因仍在，扩展点表与结构继续矛盾 |
| 四层 clean-architecture / DDD 模板 | entities/usecases/adapters/repositories 对 2k 行单人工具是过度工程，中间层是浅模块 |
| 大爆炸式一次全量重构 | 另一会话高频提交中，搬文件必然撞车；分期可独立验证与回滚 |

## 不做什么

- 不改任何能力规格的 MUST/SHALL 语义、HTTP 契约、DB 表结构、前端结构
- 不做 async SQLAlchemy 改造、DI 框架、数据迁移（本变更不动表，不触发 reset-db）
- 不预建未落地能力的空包
- 不顺手加功能；实施中的顺手发现记 todo

## 验收标准

- [ ] 每期 `make ci` 全绿（ruff + mypy + pytest + vue-tsc + vitest + wheel）
- [ ] `tests/test_structure.py` 守护通过；种违规 import 翻红
- [ ] HTTP 契约 smoke 不变（/api/health、/api/meta、题库端点、SPA 回落与未知 API 404）
- [ ] project.md 扩展点表与最终代码结构一致；architecture §4 树与代码一致
- [ ] 全部完成后按流程删除本变更目录（specs-delta 无语义增量，无需合入）