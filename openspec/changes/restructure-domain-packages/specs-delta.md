# restructure-domain-packages · 规格增量

## 结论：无 MUST/SHALL 语义增量

本变更是纯结构搬运 + import 改写：模块位置变化，7 个能力规格的行为契约逐条不变。规格中引用的路径在迁移后全部保持有效：

- `config/rubric.yaml`、`scripts/seed_samples.py`、`data/reports/` 位置不变
- interview-engine 场景引用的 `session.py` / `grader.py` 文件名不变（位于 `engine/` 下）
- `LLMProvider` / `EmbeddingProvider` / `Importer` 协议名与注册表语义不变（仅包路径移动）
- HTTP 路径、请求/响应形状、SSE 事件契约、DB schema 全部不变

因此无 ADDED / MODIFIED / REMOVED 条目。按 changes/README「改动现行规格语义必须先走变更」的反向理解：本变更不改语义，走变更目录是为了给结构搬运一个可 review、可分期、可回滚的载体。

## 文档层改动（本轮已落，实施时复核）

| 文档 | 改动 |
|---|---|
| `openspec/project.md` | 扩展点表 #2 位置 → `bank/ingest/`、契约措辞更正为 `parse(source) -> ParseOutcome`、成本去掉「CLI 子命令登记」（CLI 已收缩）；#6 → `core/db.py`，「repository 模式」更正为「SQLAlchemy + session_scope（不引入中间层）」；#7 → `<能力>/router.py` + api 组合根；#8 → `report/renderers/`。表后加注：位置为目标结构，迁移分期见本变更 |
| `docs/architecture.md` | §4 目标树替换为域优先结构；补依赖方向规则；「新增语料来源」路径更正为经 HTTP channel 暴露（CLI 不再加子命令） |
| `AGENTS.md` | ✅ Always 增包结构依赖方向规则；Commands 区「当前仅 conftest」过期措辞更正 |
| `docs/todo.md` | P2 增结构重组指针项（指向本变更，不重复任务清单） |

## 兼容性

- 外部契约不变：前端与脚本不感知后端包移动；`uvicorn pressme.api.main:app` 入口不变；wheel 打包范围（`src/pressme` + force-include rubric）不变
- import 路径全部在包内改写；pressme 是单人工具，无第三方依赖其内部模块路径
- 验证：`make ci` 全量 + 结构守护测试；每期独立提交，可单独 `git revert`