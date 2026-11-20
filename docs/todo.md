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
| Dockerfile seed 时机错误 → 容器空库 | `Dockerfile:24` seed 先于 `:26` `ENV PRESSME_DB_PATH=/data/pressme.db`：构建期写 `/app/data/`，运行期读空 VOLUME。ENV 前移或改启动时 seed；验证 `docker compose up` 后 `/api/bank/stats` total ≥ 20 |
| SPA 回落吞掉未注册 `/api/*` | `main.py:81` 回落判据未排除 `api/` 前缀：dist 构建后 `GET /api/typo` 返回 HTML 200。排除前缀 + 补 smoke 用例（web-ui「构建与交付契约」已有 MUST 与场景） |
| 旧 SQLite 库无复合唯一键迁移 | `models.py` 改 `(content_hash, source)` 复合唯一后 `create_all` 不 ALTER 旧表：旧库仍持 content_hash 单列唯一索引，跨源同题导入 IntegrityError。提供重建指引或迁移脚本（DROP INDEX + 建复合索引） |
| 前端三视图 MUST 项未实现 | ReportView 未渲染 `comments`（综合评语）、「均分不含评估失败轮」脚注非无条件、雷达 `max:5` 硬编码（分制应随 rubric）；BankView 无排除开关（只有「已排除」标签）；ProfileView 无 JSON 原地校正 UI。按 web-ui 规格补齐 |
| SSE 契约收口后的代码对齐 | 规格已定（c666ed2 评审后）：新增 `GET /sessions/{id}/events` 通道、answer 流只留 feedback/done/error、done 含 `evaluation_failed`、`PRESSME_MAX_ANSWER_CHARS` 后端校验。待实现：events 端点与有界补发缓冲、config 增 `max_answer_chars`、`types.ts` DonePayload 补 `evaluation_failed` 并与规格形状对齐（现缺 weights/profile_snapshot 消费声明）、`client.ts` lastEventId 接入 events 重连、InterviewView `MAX_ANSWER_CHARS` 改读配置 |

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
| routes.py 体例 | docstring 仍写 3 事件（规格已 4 种）；`:44-47` 死代码 `create_app` 与 main.py 重复，删除 |
| smoke 缺口 | 补 dist 构建后深链回落（`/report/3` → 200 HTML）与未知 `/api/*` → JSON 404 两用例 |
| InterviewScore 缺画像快照列 | report 规格 MUST 记录 `profile_snapshot`，`models.py` 只有 weights_json 无处存快照；加列（JSON 串）并同步重建测试库 |

## P3（产品扩展，暂不做）

| 项 | 为什么不现在做 |
|---|---|
| `drill` 复训闭环（弱项 → 1/3/7 天重排） | 依赖 report 先落地；报告目前还是空的，训练集无从生成 |
| JD 定向面试（JobTarget 作为第三路选题信号） | 需先有可用的检索与题库，否则权重乘子无处施力 |
| 语音输入 / 表达维度效度 | 纯文本输入下 `communication` 测的是写作；要么改维度名，要么加 ASR。属产品定位决定，非规格缺陷 |
| 深色模式 / 移动端 | 已写入 project.md 范围边界（明确不做） |
