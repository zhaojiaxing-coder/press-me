# restructure-domain-packages · 实施清单

每条都要能独立验证。写完一条勾一条，不要批量勾。

## 准备

- [x] 读 7 能力规格与 architecture §4/§6（本轮已完成）
- [x] 文档层改动落地：project.md 扩展点表、architecture §4 目标树、AGENTS 依赖规则、todo 指针（本轮已完成）
- [ ] 与另一会话协调执行窗口（避开高频提交期；每期开工前 rebase 到最新 main）
- [ ] `make ci` 基线全绿

## P1 · 共享内核与组合根（纯搬运 + import 改写）

- [ ] `core/`：config.py / db.py / hashing.py 搬入，全仓 import 改写
- [ ] `api/`：/api/health 与 /api/meta → `api/meta.py`；SPA 挂载 / 深链回落 / 未构建页 → `api/web.py`；main.py 只留 create_app + lifespan + router 装配
- [ ] `models.py` 按域拆：Question/SyncState → `bank/models.py`，Session/Turn → `engine/models.py`，InterviewScore → `report/models.py`，Profile → `profile/models.py`；Base 留 `core/db.py`；init_db 的表注册由各域 models 随 router import 完成
- [ ] `make ci` 全绿；smoke / schema 校验 / meta 用例不改断言且通过

## P2 · bank 域包

- [ ] `bank.py` → `bank/service.py`（编排）+ `bank/jobs.py`（长任务）；routes.py 中题库 schema → `bank/schemas.py`、题库端点 → `bank/router.py`
- [ ] `ingest/` → `bank/ingest/`、`retrieve/` → `bank/retrieve/`（整体搬，注册表与 docstring 路径同步）
- [ ] `cli.py` 改调 `bank.service`；tests 随域分组（tests/bank/…）
- [ ] `make ci` 全绿

## P3 · report 搬出与能力包成型

- [ ] `engine/report/` → `report/renderers/`；report 的 service/router/schemas 随 report 能力落地创建
- [ ] `rubric.py` → `engine/rubric.py`（report 经其公开接口消费）；engine 补 router/schemas/service/session/grader
- [ ] `profile/` 包随 resume-profile 落地创建
- [ ] `make ci` 全绿

## 测试

- [ ] 用例：`tests/test_structure.py` —— AST 扫描 import 方向：core 不 import 任何能力；能力不 import 其他能力的 models/内部模块（对方 service 公开接口除外）；api/ 只做装配与跨域运行期口径
- [ ] 变异验证：在 engine 种 `from pressme.bank import models` → 守护翻红；在 core 种 `from pressme.bank.service import import_path` → 翻红

## 文档

- [ ] specs-delta 无语义增量：确认现行规格无需改动后，按流程删除本变更目录
- [ ] project.md 扩展点表与 architecture §4 同最终代码复核（位置本轮已改目标值）
- [ ] docs/todo.md 删除结构重组指针项
- [ ] AGENTS Commands 若模块路径变化则同步（uvicorn 入口 pressme.api.main:app 不变）

## 顺带（不算在本次验收内）

- [x] AGENTS Commands「当前仅 conftest」措辞过期（已有 59 条用例），本轮已更正
- [ ] 搬运中发现的小问题记 todo，不当场改