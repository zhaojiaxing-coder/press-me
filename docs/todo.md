# press-me · 待办台帐

本文件是**唯一待办清单**：`docs/architecture.md` §6 只记「骨架 vs 目标形态」的实现差距，本文件记文档层、产品层与已知缺陷。完成一项就删掉该项，不留「已完成」区。

记录格式：`级别 | 项 | 触发条件 / 判定标准`。级别沿用评审口径：P1 = 会导致返工或口径失效，P2 = 精度与体例问题，P3 = 可选。

## P1

| 项 | 触发条件 / 判定标准 |
|---|---|
| 飞书同步的「删除与改题号」策略未定 | 文档被删或题号重排后，旧题是否归档/清理；当前规格只定义按 `update_time` 增量拉取。首次真实同步前必须定 |
| `sync_state.last_update_time` 存为字符串 | `models.py` 中该列是 `String(50)`，与飞书返回的时间类型比较易错（字符串序 vs 时间序）。实现 `sync feishu` 前改为 `DateTime` 或显式存 UTC 毫秒 |
| 状态机缺 `abandoned` / 超时态 | 会话启动后从未回答会永久停在 `questioning`；`pressme interview list` 需要能区分「进行中」与「已搁置」 |
| `reported` 在重启后可能不可达 | 报告生成「非阻塞」在单进程内只能靠 BackgroundTasks，进程重启则停在 `finished`。需补「`finished` 超过 N 分钟未 `reported` 则重试」或改由 `report regen` 兜底并写入规格 |
| 评分校准集（第 7 能力 `eval`） | 20 条人工标注回答；`temperature=0`；同输入 3 次方差 ≤0.3、决策一致；同时给出「feedback 是否升级为独立调用」的判据（≥30% 轮次被判「无信息量」则升级） |

## P2

| 项 | 触发条件 / 判定标准 |
|---|---|
| `models.py` 自述不准确 | 文件头写「与 Domain Model 一一对应」，实际 `tags` 是逗号分隔串（含逗号的标签会碎）、`skills` / `projects` 是 JSON 串。改述为「目标 schema，差异见 §6」或改用 JSON 列 |
| 缺 `openspec/changes/` 与变更模板 | `AGENTS.md` 强制「新功能先建变更」，但目录与 proposal/specs/tasks 模板都不存在。下一个新功能开工前补 |
| README 口径 | 徽章写 PostgreSQL/pgvector 未标「(目标)」；状态列把「录放 mock」与「协议已实现」混在一格，实际只有 `tests/conftest.py` 的按次出队 `FakeLLM`（无 hash 查表、无录制回放） |
| README 缺演示物 | 无对话截图 / GIF。秋招场景下这三秒决定是否继续看，前端工作台落地后补一张会话截图 |
| CI 未含前端 | 目标形态写「Gitee GO 跑 ruff + mypy + pytest」，未含 `npm run type-check` 与 `npm run build`；多阶段 Dockerfile 落地时一并补 |
| 单场费用提示 | 已记 token 用量（interview-engine「上下文预算」），但未设硬上限与超额告警 |

## P3（产品扩展，暂不做）

| 项 | 为什么不现在做 |
|---|---|
| `drill` 复训闭环（弱项 → 1/3/7 天重排） | 依赖 report 先落地；报告目前还是空的，训练集无从生成 |
| JD 定向面试（JobTarget 作为第三路选题信号） | 需先有可用的检索与题库，否则权重乘子无处施力 |
| 语音输入 / 表达维度效度 | 纯文本输入下 `communication` 测的是写作；要么改维度名，要么加 ASR。属产品定位决定，非规格缺陷 |
| 深色模式 / 移动端 | 已写入 project.md 范围边界（明确不做） |
