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
| Dockerfile seed 时机错误 → 容器空库 | `Dockerfile:24` seed 先于 `:26` `ENV PRESSME_DB_PATH=/data/pressme.db`：构建期写 `/app/data/`，运行期读空 VOLUME。ENV 前移或改启动时 seed；验证 `docker compose up` 后 `/api/bank/stats` total ≥ 20 |
| 旧 SQLite 库无迁移路径 | `models.py` 改 `(content_hash, source)` 复合唯一、并新增 `excluded` / `embedding` / `embedded_at` 列后，`create_all` 不会 ALTER 旧表：旧库缺列直接报 `no such column`。提供重建指引（`rm data/pressme.db && make setup`）或迁移脚本 |
| 前端三视图 MUST 项未实现 | ReportView 未渲染 `comments`（综合评语）、「均分不含评估失败轮」脚注非无条件、雷达 `max:5` 硬编码（分制应随 rubric）；BankView 无排除开关（只有「已排除」标签）；ProfileView 无 JSON 原地校正 UI。按 web-ui 规格补齐 |
| SSE 契约（单通道）代码对齐 | 规格已回退为单通道：`feedback → done → question`（同一响应内有序）。待做：`types.ts` 的 `DonePayload` 补 `evaluation_failed`、新增 `QuestionPayload`；`ReportView` 类型补 `weights` / `profile_snapshot`；`InterviewView` 的 `MAX_ANSWER_CHARS` 改由 `GET /api/meta` 下发（静态 bundle 读不到 `.env`，否则「前后端同值」不可执行） |

## P2

| 项 | 触发条件 / 判定标准 |
|---|---|
| `models.py` 自述不准确 | 文件头写「与 Domain Model 一一对应」，实际 `tags` 是逗号分隔串（含逗号的标签会碎）、`skills` / `projects` 是 JSON 串。改述为「目标 schema，差异见 §6」或改用 JSON 列 |
| 缺 `openspec/changes/` 与变更模板 | `AGENTS.md` 强制「新功能先建变更」，但目录与 proposal/specs/tasks 模板都不存在。下一个新功能开工前补 |
| README 口径 | 徽章写 PostgreSQL/pgvector 未标「(目标)」；状态列把「录放 mock」与「协议已实现」混在一格，实际只有 `tests/conftest.py` 的按次出队 `FakeLLM`（无 hash 查表、无录制回放） |
| README 缺演示物 | 无对话截图 / GIF。秋招场景下这三秒决定是否继续看，前端工作台落地后补一张会话截图 |
| CI 未含前端 | 目标形态写「Gitee GO 跑 ruff + mypy + pytest」，未含 `npm run type-check` 与 `npm run build`；多阶段 Dockerfile 落地时一并补 |
| 单场费用提示 | 已记 token 用量（interview-engine「上下文预算」），但未设硬上限与超额告警 |
| 对比度不达标 | `styles.css:8` `--muted:#8a867e` 对 #f7f6f3 背景 3.35:1、对白面板 3.63:1（计算值），均低于 web-ui 要求的 4.5:1；加深 muted 色值并复算 |
| 前端测试口径与入口 | architecture §5 已改述现状；仍缺 IME/禁用条件用例，Makefile 无 vitest 目标、AGENTS Commands 无前端测试命令（package.json 已有 `test: vitest run`） |
| IME 防护 Safari 时序 | `composing \|\| event.isComposing` 在 Safari 下 compositionend 先于 keydown，选字后最后一次 Enter 可能误发（静态推断，未真浏览器验证）；补 `keyCode === 229` 判断并实测 |
| compose `env_file` 必需 | `docker-compose.yml:7` 缺 `.env` 时 `docker compose up` 直接报错，与零配置启动叙事冲突；改 `required: false` 或文档注明先 `cp .env.example .env` |
| 导入先查后插无并发保护 | `bank.py:_import_one` 的 exists 检查与 insert 非原子：并发导入同一文件时一方 IntegrityError 回滚整文件（违反「已成功条目保持入库」）。改逐条 savepoint 或捕获 IntegrityError 记为 skipped |
| InterviewScore 缺画像快照列 | report 规格 MUST 记录 `profile_snapshot`，`models.py` 只有 weights_json 无处存快照；加列（JSON 串）并同步重建测试库 |

## P3（产品扩展，暂不做）

| 项 | 为什么不现在做 |
|---|---|
| `drill` 复训闭环（弱项 → 1/3/7 天重排） | 依赖 report 先落地；报告目前还是空的，训练集无从生成 |
| JD 定向面试（JobTarget 作为第三路选题信号） | 需先有可用的检索与题库，否则权重乘子无处施力 |
| 语音输入 / 表达维度效度 | 纯文本输入下 `communication` 测的是写作；要么改维度名，要么加 ASR。属产品定位决定，非规格缺陷 |
| 深色模式 / 移动端 | 已写入 project.md 范围边界（明确不做） |
