# press-me · 待办台帐

本文件是**唯一待办清单**：`docs/architecture.md` §6 只记「骨架 vs 目标形态」的实现差距，本文件记文档层、产品层与已知缺陷。完成一项就删掉该项，不留「已完成」区。

记录格式：`级别 | 项 | 触发条件 / 判定标准`。级别沿用评审口径：P1 = 会导致返工或口径失效，P2 = 精度与体例问题，P3 = 可选。

## P1

| 项 | 触发条件 / 判定标准 |
|---|---|
| 飞书同步的「删除与改题号」策略未定 | 文档被删或题号重排后，旧题是否归档/清理；当前规格只定义按 `update_time` 增量拉取。首次真实同步前必须定 |
| `sync_state.last_update_time` 存为字符串 | `models.py` 中该列是 `String(50)`，与飞书返回的时间类型比较易错（字符串序 vs 时间序）。实现飞书同步前改为 `DateTime` 或显式存 UTC 毫秒 |
| 状态机缺 `abandoned` / 超时态 | 会话启动后从未回答会永久停在 `questioning`；`GET /api/sessions`（SessionSummary）需要能区分「进行中」与「已搁置」 |
| `reported` 在重启后可能不可达 | 报告生成「非阻塞」在单进程内只能靠 BackgroundTasks，进程重启则停在 `finished`。需补「`finished` 超过 N 分钟未 `reported` 则重试」或改由报告重试接口兜底并写入规格 |
| 嵌入 / 飞书同步的 HTTP 契约未定稿 | CLI 收缩后这两项只剩 HTTP 入口：嵌入需要异步任务 + 进度查询，飞书同步需要增量游标与逐篇结果。两者形状随 embedding-provider / question-bank 实现时一并定稿，并回写归属规格 |
| 向量通道与 pgvector 迁移 | `Question.embedding` 已留列但以 JSON 文本存放，检索当前恒为纯 BM25（`degraded = true`）。需 embedding-provider + 嵌入触发入口 + pgvector 列，才谈得上「混合检索」；在此之前 README 与规格里的「BM25 + pgvector」都只是目标形态 |
| 评分校准集（第 7 能力 `eval`） | 20 条人工标注回答；`temperature=0`；同输入 3 次方差 ≤0.3、决策一致；同时给出「feedback 是否升级为独立调用」的判据（≥30% 轮次被判「无信息量」则升级） |
| Docker 构建与启动期 seed 未实测 | `Dockerfile` 已改：构建期不再 seed，启动时 `python scripts/seed_samples.py && exec uvicorn`（幂等）。本机 docker daemon 未启动，无法验证「构建 → 起容器 → `GET /api/bank/stats` total ≥ 20」这条链，需在有 docker 的机器上补一次（连同 `/api/meta` 的 rubric CWD 路径修复一起验证） |
| 旧库无自动迁移 | 结构变更（复合唯一键、新增列）只能靠 `make reset-db` 重建，会丢已导入语料。PostgreSQL 迁移时应一并引入 Alembic 或手写迁移脚本 |
| 画像页 JSON 校正未实现 | 报告综合评语、均分脚注、分制随 rubric、题库逐行排除开关与按 source 批量入口均已补；剩画像 JSON 原地校正，依赖 `/api/profiles` 落地 |

## P2

| 项 | 触发条件 / 判定标准 |
|---|---|
| `models.py` 自述不准确 | 文件头写「与 Domain Model 一一对应」，实际 `tags` 是逗号分隔串（含逗号的标签会碎）、`skills` / `projects` 是 JSON 串。改述为「目标 schema，差异见 §6」或改用 JSON 列 |
| 缺 `openspec/changes/` 与变更模板 | `AGENTS.md` 强制「新功能先建变更」，但目录与 proposal/specs/tasks 模板都不存在。下一个新功能开工前补 |
| README 缺演示物 | 无对话截图 / GIF。秋招场景下这三秒决定是否继续看，前端工作台落地后补一张会话截图 |
| CI 未含前端 | 目标形态写「Gitee GO 跑 ruff + mypy + pytest」，未含 `npm run type-check` 与 `npm run build`；多阶段 Dockerfile 落地时一并补 |
| 单场费用提示 | 已记 token 用量（interview-engine「上下文预算」），但未设硬上限与超额告警 |
| 前端用例缺口 | `make web-test` 与 AGENTS 命令已补；仍缺 IME 组合态、发送禁用条件两条用例（分帧器已有 5 条） |
| IME 防护 Safari 时序 | `composing \|\| event.isComposing` 在 Safari 下 compositionend 先于 keydown，选字后最后一次 Enter 可能误发（静态推断，未真浏览器验证）；补 `keyCode === 229` 判断并实测 |
| compose `env_file` 必需 | `docker-compose.yml:7` 缺 `.env` 时 `docker compose up` 直接报错，与零配置启动叙事冲突；改 `required: false` 或文档注明先 `cp .env.example .env` |
| 导入先查后插无并发保护 | `bank.py:_import_one` 的 exists 检查与 insert 非原子：并发导入同一文件时一方 IntegrityError 回滚整文件（违反「已成功条目保持入库」）。改逐条 savepoint 或捕获 IntegrityError 记为 skipped |
| ReportView 雷达分制竞态与措辞 | meta 晚于报告到达时 `scaleMax` 更新不触发重绘（缺 `watch(scaleMax)`）；脚注「分制 X 分制」措辞重复。默认 5 分制无可见影响，改分制后暴露 |
| reset-db 忽略 DB_PATH 覆盖 | `Makefile` reset-db 写死 `data/pressme.db`；应读 `PRESSME_DB_PATH`（缺省同值），否则自定义库路径时重置错库 |

## P3（产品扩展，暂不做）

| 项 | 为什么不现在做 |
|---|---|
| `drill` 复训闭环（弱项 → 1/3/7 天重排） | 依赖 report 先落地；报告目前还是空的，训练集无从生成 |
| JD 定向面试（JobTarget 作为第三路选题信号） | 需先有可用的检索与题库，否则权重乘子无处施力 |
| 语音输入 / 表达维度效度 | 纯文本输入下 `communication` 测的是写作；要么改维度名，要么加 ASR。属产品定位决定，非规格缺陷 |
| 深色模式 / 移动端 | 已写入 project.md 范围边界（明确不做） |
