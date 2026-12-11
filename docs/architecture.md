# press-me 架构设计

## 1. 总体分层

```
┌─────────────────────────────────────────────────────┐
│ 前端层  frontend/（Vue 3 + TS + Vite）                │
│         └ build → src/pressme/web/dist/ → 挂载于 /      │
├─────────────────────────────────────────────────────┤
│ 接入层  cli.py（Typer，仅 import）                     │
│         api/ 组合根（main/meta/web）+ 各域 router       │
├─────────────────────────────────────────────────────┤
│ 引擎层  engine/session.py（状态机）                    │
│         engine/grader.py（rubric 评估）                │
│         engine/strategies/（出题与追问，可插拔）         │
│         engine/types/（面试类型，可插拔）                │
├─────────────────────────────────────────────────────┤
│ 能力层  bank/（ingest 三通道导入 + retrieve 混合检索 + jobs）│
│         report/（聚合 + renderers/，可插拔）            │
│         profile/（画像解析与校正）                      │
├─────────────────────────────────────────────────────┤
│ 抽象层  llm/（LLMProvider 协议 + 双实现 + mock）        │
│         embedding/（EmbeddingProvider 协议 + 双实现 + mock）│
├─────────────────────────────────────────────────────┤
│ 数据层  core/db.py（Base + session_scope；models 按域拆）│
│         PostgreSQL 16 + pgvector（make pg-up / Compose）│
└─────────────────────────────────────────────────────┘
```

> 域优先结构已落地（2026-11-21）；未落地能力的包内文件随实现生长，不预建空壳。依赖方向由 `tests/test_structure.py` 守护。

依赖方向严格自上而下：引擎层可依赖能力层与抽象层，**反向依赖为零**。能力层之间不互相 import 内部模块（bank 不 import engine；跨域只走对方 service 公开函数）。前端只经 HTTP/SSE 与后端交互：不 import 任何 Python 侧代码，不持有供应商密钥，不重算评分口径。

## 2. 核心数据流

### 导入流（一次性，离线）

```
本地 md/xml ─┐
飞书 docx  ──┼→ Importer.parse() → Question（统一 schema）→ db
外部 URL   ─┘         ↑ 三通道同契约，新增来源不改下游
```

### 嵌入流（导入后自动触发，可经题库页嵌入入口手动补跑）

```
Question → EmbeddingProvider.embed() → pgvector vector 列（1024 维）
              ↑ 失败不阻塞导入：该题退化为仅 BM25 可召回，记录 failed[] 原因
              入口：POST /api/bank/embed → 202 {job_id,total} → GET /api/bank/jobs/{id}
```

### 选题流（检索如何进入面试）

```
Profile.skills ─┐
查询上下文 ─────┼→ bank/retrieve/hybrid.py → 候选题（top 20）→ strategies 消费
                │   BM25 ∥ pgvector 向量 → RRF 融合 → content_hash 去重
                └   查询词现场嵌入；库中无向量或嵌入失败才降级纯 BM25
```

`retrieve/pgvector.py` 的两条实测结论（`make bench-recall`，合成分簇数据 1 万条 × 1024 维，
20 条探针，recall@20）：无过滤 `ef_search=40` 召回 100%、2.5ms（精确顺序扫描 13.4ms）；
带 1% 选择性 `topic` 过滤时，HNSW 事后过滤召回归 **0%**（候选被过滤条件滤空），
`hnsw.iterative_scan=relaxed_order` 回到 100%、6.8ms —— 代码里一律开启，低版本 pgvector 自动跳过。

### 面试流（在线，流式）

```
POST /sessions/{id}/answer
  → session.py 状态机（持久化每轮）
  → grader.py：LLMProvider.chat(json_mode=True) → Verdict JSON（每轮仅一次调用）
  → strategies[default].follow_up / next_question（消费 Verdict）
  → answer 流：feedback（verdict.feedback 分段推送）→ done（verdict + 下一动作）→ question（下一题文本）
```

## 3. 关键设计决策

| 决策 | 选择 | 理由 | 被拒绝的替代 |
|---|---|---|---|
| 检索 | 混合检索：BM25 + pgvector 向量 + RRF 融合 | BM25 保术语精确匹配；向量补语义关联（「JVM 调优」→「GC 算法」关键词不重叠）；RRF 免分数归一化 |
| 向量索引 | pgvector HNSW（`vector_cosine_ops`） | 1 万条 × 1024 维实测：HNSW 中位 **0.5ms**，PG 顺序全扫 16ms，进程内「取回 + 纯 Python 余弦」**667ms**（取回 306 + 计算 361）。索引把检索从 O(N) 变成近似 O(log N)，1 万以上才谈得上交互式 | 纯 BM25：语义关联题召回不到；纯向量：术语题（「MVCC」）精度差；Qdrant/Milvus：千题量级引独立服务属过度工程 |
| 对话传输 | SSE | 单向流式、断线可重连、比 WS 轻 | WebSocket：面试无需双向高频，WS 徒增复杂度 |
| LLM 调用 | 协议 + 录放 mock | 单测离线、CI 无密钥、可换供应商 | 直连 SDK：锁死供应商，测试发真实请求 |
| 状态持久化 | PostgreSQL + 显式状态机 | 中断可恢复；状态迁移可单测；与 pgvector 同库，向量与业务数据免双源同步 | 内存态：进程一死面试全丢 |
| 简历隐私 | 本地解析，原文只留本地库、不进仓库与响应 | 简历是敏感数据，.gitignore 硬边界 | 调云端解析 API：隐私红线 |
| 语料版权 | 离线一次性导入 | 第三方题库原文不进仓库 | 运行时爬取：反爬/版权/稳定性 |
| 前端 | Vue 3 + Vite + TS 单页应用，构建产物由 FastAPI 静态挂载 | 视图从 1 个增至 5 个（面试 / 报告 / 题库 / 画像 / 会话列表），流式状态、路由与图表用框架表达的成本低于手写；TS 为作者指定，Vue 3 有存量经验；产物是纯静态，运行时不引 Node | 原生 JS 单页（原方案，已弃用：5 视图手写状态与路由的维护成本高于构建链）；Nuxt/Next SSR（本地单用户无收益，多一层 Node 服务）；Element Plus 等组件库（界面以自定义聊天/报告布局为主，样式覆盖成本不划算）；Svelte（产物更小，但无存量经验、招聘信号弱） |
| 前端流式 | `fetch` + `ReadableStream` 解析 `text/event-stream` | 回答经 `POST` 提交，`EventSource` 只支持 GET，无法承载；可携带请求体与自定义头 | `EventSource` + 答案塞 URL（长度与语义都不合适）；WebSocket（面试无需双向高频） |

## 4. 扩展点与新增路径

按 `openspec/project.md` 扩展点表的落地结构。**域优先结构已落地（2026-11-21）**：协议与注册表就位（`llm/base`、`bank/ingest/base`、`engine/strategies/base`、`engine/types/base`、`report/renderers/base`）；未落地能力的文件（`engine/session.py`、`grader.py`、`report` 各渲染器）随实现生长，不预建空壳；存储为 PostgreSQL 16 + pgvector 单栈，现状见 §6。

```
src/pressme/
├── core/                  # 共享内核：被能力 import，绝不反向
│   ├── config.py          #   Settings
│   ├── db.py              #   Base / engine / session_scope / init_db + assert_schema
│   └── hashing.py         #   content_hash 跨通道契约
├── llm/                   # seam：LLMProvider
│   ├── base.py            #   协议 + LLMError + 注册表
│   ├── dashscope.py       #   默认实现
│   ├── ollama.py          #   本地实现
│   └── mock.py            #   录放 mock（测试用）
├── embedding/             # seam：EmbeddingProvider（base 协议/注册表 + dashscope/ollama/mock + 查询缓存）
│   ├── base.py            #   协议 + 注册表
│   ├── dashscope.py       #   默认实现（text-embedding-v3，1024 维）
│   ├── ollama.py          #   本地实现
│   ├── mock.py            #   确定性 mock（hash 派生固定向量，测试用）
│   └── query_cache.py     #   查询词嵌入的有界 TTL+LRU 缓存（失败不缓存）
├── bank/                  # 能力：question-bank
│   ├── router.py          #   /api/bank/*、/api/questions、/api/search、/api/bank/jobs
│   ├── schemas.py         #   ImportResult / QuestionView / SearchResult / JobStatus
│   ├── service.py         #   导入 / 排除 / 统计 / 检索编排
│   ├── jobs.py            #   长任务（202 + 进度查询）
│   ├── models.py          #   Question / SyncState
│   ├── ingest/            #   扩展点 #2：base / local_file / feishu_doc / web_url
│   └── retrieve/          #   bm25 / pgvector / hybrid（bank 内部实现）
├── engine/                # 能力：interview-engine
│   ├── router.py          #   /api/sessions/*
│   ├── schemas.py         #   SessionView / TurnView / SSE 载荷
│   ├── service.py         #   会话编排入口 + 跨域窄视图读接口
│   ├── models.py          #   Session / Turn
│   ├── session.py         #   状态机（不含任何具体选题规则）
│   ├── grader.py          #   rubric 评估（维度从 config 读）
│   ├── rubric.py          #   评分配置契约（report 经公开接口消费）
│   ├── strategies/        #   扩展点 #3：base / skill_first
│   └── types/             #   扩展点 #4：base / technical
├── report/                # 能力：report（与 engine 平级）
│   ├── router.py          #   /api/sessions/{id}/report、/api/reports
│   ├── schemas.py         #   ReportView / ReportSummary
│   ├── service.py         #   聚合（均分 / 强弱项 / tokens）
│   ├── models.py          #   InterviewScore
│   └── renderers/         #   扩展点 #8：base / markdown
├── profile/               # 能力：resume-profile
│   ├── router.py          #   /api/profiles：导入 / current / {id} / PATCH
│   ├── schemas.py         #   Education / Project / ProfileView / ProfilePatch
│   ├── service.py         #   新增画像 / current / PATCH 原地校正
│   ├── models.py          #   Profile（raw_text/source_path 只留库，不进响应）
│   └── parser.py          #   pypdf 本地取文 + 技能/项目/教育启发式解析（不发远端）
├── api/                   # 组合根：只装配，无业务
│   ├── main.py            #   create_app：挂各域 router + lifespan
│   ├── meta.py            #   /api/health、/api/meta（跨域运行期口径）
│   └── web.py             #   SPA 挂载 / 深链回落 / 未构建页
├── cli.py                 # 薄适配器：pressme import → bank.service
└── web/                   # 前端静态根
    └── dist/              #   构建产物（不进 git）；缺失时返回构建提示页
config/rubric.yaml         # 评分维度与强弱项阈值（扩展点 #5，配置驱动）

frontend/                  # 前端工程（Vue 3 + TS + Vite，独立 package.json）
├── src/
│   ├── views/             # interview / report / bank / profile / sessions（扩展点 #10）
│   ├── components/        # 气泡、维度卡、逐轮表、导入面板
│   ├── stores/            # Pinia：session / report / bank / profile
│   ├── api/               # HTTP 客户端 + SSE 解析器（分帧、重连）
│   └── router.ts
└── vite.config.ts         # base=/，dev proxy /api → :8000
```

**依赖方向（单向）**：`api/cli → 各能力 → llm/embedding/core`。core 被能力 import、绝不反向；跨域只走对方 service 的公开函数（engine 选题调 `bank.service.search`，report 读 engine 暴露的窄视图读接口），禁止 import 对方的 models/内部模块。建表注册由各域 models 随 router 被 import 完成，组合根挂 router 时自然集齐。

**新增一个 LLM 供应商**：`llm/` 加一个实现文件 → `base.py` 注册表加一行 → `.env.example` 补说明。引擎零修改。
**新增一个 Embedding 供应商**：`embedding/` 加一个实现 → `base.py` 注册表加一行。检索与引擎零修改。
**新增一种语料来源**：`bank/ingest/` 加一个实现 → 注册表登记 → 经 `POST /api/bank/import` 的 channel 参数暴露（CLI 只承担文件系统批量导入，不加子命令）。下游检索零修改。
**新增一种面试策略/类型**：`engine/strategies|types/` 加一个文件 + 注册。`session.py` / `grader.py` 零修改。
**新增一种报告格式**：`report/renderers/` 加一个渲染器 + 注册。聚合逻辑零修改。
**新增一个 HTTP 端点**：归属能力的 `router.py` 加路由，`api/main.py` 挂载；跨域运行期口径放 `api/meta.py`。
**新增一个前端视图**：`frontend/src/views/` 加一个 `.vue` → `router.ts` 加一行路由 → 侧栏加一个入口。后端零修改，口径仍来自 API。

## 5. 测试策略

| 层 | 测试方式 | 网络 |
|---|---|---|
| 导入解析 | fixtures 样本文件（md/xml；HTML 待 URL 通道）→ 断言 Question 字段与两层失败语义（已实现） | 否 |
| 检索 | 候选集 + 固定 vector_scores → 断言 BM25 排序、RRF 融合、content_hash 去重与降级；查询词嵌入走 MockEmbeddingProvider 的双通道用例已实现 | 否 |
| 嵌入 | MockEmbeddingProvider（hash 派生确定性向量）→ 断言批量顺序、维度一致性校验、重试与逐条降级、任务 202→done 轮询、维度不符不破坏已有向量 | 否 |
| 面试引擎 | MockProvider 录放 → 断言状态迁移、兜底规则（追问上限/主问题上限/不重题/耗尽收尾） | 否 |
| 报告 | 构造 turns → 断言结构与失败轮排除 | 否 |
| API | FastAPI TestClient + mock provider | 否 |
| 画像 | 中文简历样本 → 断言技能去重、项目字段、教育；扫描件 422 不写库；PATCH 只覆盖显式字段并标记 `manually_edited`，`raw_text` 不出现在任何响应 | 否 |
| 前端 | Vitest：SSE 分帧、输入判定、画像 JSON 字段定位、组件级断言（报告缺失轮、报告深链自动加载、追问气泡缩进、画像导入与校正） | 否 |

测试基线原则：引擎与检索已落地，每条「兜底规则」（追问上限随配置、主问题上限、evaluation_failed 不中断且不计均分、嵌入失败降级 BM25、会话内不重题、题库耗尽收尾、excluded 题不召回）均有对应用例，缺一条即视为该能力未完成；报告口径（权重、阈值、样本不足、失败轮排除、重生成归档）同样有断言。对声称的守卫，变异测试验证（种假违规 → 测试翻红）。

> 文档层与产品层待办（不在本清单重复）见 [docs/todo.md](todo.md)。
>
> 题库剩余差距：飞书增量同步与外部 URL 导入。向量通道与嵌入已全链路打通（`retrieve/pgvector.py` 的 `<=>` + HNSW，1 万条实测 0.5ms；`embedding/` 的 DashScope / Ollama / mock 三实现；`POST /api/bank/embed` 202 + `GET /api/bank/jobs/{id}` 轮询；导入后自动嵌入；`bank.search` 现场嵌入查询词）；召回已实测并据此开了 iterative scan，剩余是真实语料复测（见 todo）。

## 6. 部署形态与实现状态

**目标形态**：单人本地工具，`docker compose up` 一键起 API + PostgreSQL/pgvector 两服务，PG 数据落盘卷；前端在 Dockerfile 多阶段构建中由 `node:22-slim` 编译为静态产物，运行镜像只含 Python，不引 Node 运行时。CI：GitHub Actions 跑 ruff + mypy --strict + pytest（全离线，LLM 走录放 mock、嵌入走确定性 mock，不调真实 API）。

**当前骨架与目标的差距**（实现 question-bank 时一并收口，此前部署文件不代表目标形态）：

- ~~存储为 SQLite~~ 已切换为 **PostgreSQL 16 + pgvector 单栈**（SQLite 路径删除）：`core/config.py` 的 `db_url` 唯一入口，`embedding` 是原生 `vector(1024)`，检索走 `<=>`；`init_db()` 建 `vector` 扩展与 HNSW 索引（`vector_cosine_ops`）；
- 结构变更不做数据迁移：旧库一律视为脏数据，`make reset-db` 重建；`init_db()` 启动时校验关键列并给出该指示；
- ~~`docker-compose.yml` 为单服务、`Dockerfile` 用 `PRESSME_DB_PATH`~~ 已收口：compose 为 `pgvector/pgvector:pg16` + API 两服务（`depends_on: service_healthy`，端口均绑 `127.0.0.1`），`Dockerfile` 多阶段构建前端、启动时幂等 seed；本机无 compose 插件，`make pg-up` 直接用 `docker run/start` + `pg_isready` 等就绪，不依赖插件；
- ~~CLI 命令树~~ 已收缩为单一职责：只保留 `pressme import <文件|目录>`（文件系统批量，前端做不到）与 `version`；统计/检索/排除/面试/报告一律走 HTTP 与工作台，不再维护第二套入口；
- ~~`max_turns` 更名 `max_questions`、`InterviewScore` 四固定列改 JSON~~ 已收口：配置字段与模型均跟随 `config/rubric.yaml`（扩展点 #5 的「改配置零代码」由此成立）。
- ~~前端骨架页未挂载、`GET /` 404~~ 已收口：`frontend/`（Vue 3 + TS）构建产物由 FastAPI 挂载，未构建时 `/` 返回提示页，深链回落与 `/api` 优先级均有回归用例；骨架页已删除。
- ~~画像只能读不能改~~ 已收口：`profile/` 本地解析 PDF、`/api/profiles` 提供导入 / current / PATCH，画像页可 JSON 原地校正并定位字段错误；简历原文与来源路径只留库、不进响应。画像选题信号已由 `engine/strategies/skill_first.py` 消费：技能与项目文本作为查询走混合检索。
- ~~面试与报告接口是 501 占位~~ 已收口：`engine/session.py` 显式状态机 + `grader.py` 单次调用评估 + `strategies/skill_first.py` 画像选题；`report/service.py` 聚合四维均分与专题强弱项，`renderers/markdown.py` 落盘 `data/reports/`，结构化快照写 `interview_scores.report_json`。SSE 固定 feedback → done → question；追问上限、主问题上限、题库耗尽在状态机层兜底。
- ~~查询词每次现场嵌入都重复计费~~ 已收口：`embedding/query_cache.py` 按 provider / 模型 / 维度 / 原查询词做有界 TTL+LRU 缓存，失败不缓存，模型切换由 key 隔离；`reset_providers()` 同时清空。
- ~~导入只支持本地 md/xml，URL 通道为 501~~ 已收口（飞书仍为 501）：`bank/ingest/web_url.py` 先判 `robots.txt`（Disallow 命中不抓正文）、15s 超时按失败报原因、同域内容请求 ≥2s 礼貌延迟；正文按 h1-h6 层级转 markdown 后交给 `parse_markdown`，与本地 md 通道共用同一份切题实现，`source = url:<域名>`。落库口径抽为 `service._persist`，三通道共用。
- ~~LLM 只有协议与注册表，没有可用实现~~ 已收口：`llm/` 补齐 DashScope（OpenAI 兼容模式）、Ollama、录放 mock 三实现，`get_provider()` 按 `PRESSME_LLM_PROVIDER` 取并缓存实例；错误统一成 `LLMError` 层级并带 `retryable`，`chat_with_retry` 是唯一重试入口（只重试 `retryable=True`，至多 2 次）。认证头随请求走而非随 client，client 可注入后 key 变更仍立即生效。录放 mock 以「消息 + json_mode 的 hash」为键，录制模式把真实响应落盘后即可离线回放。供应商隔离有结构守护：`engine/` 与 `report/` import 具体实现即翻红。
- ~~飞书通道 501~~ 已收口：`bank/ingest/feishu_doc.py` 用 `drive/v1/files` 列文件夹（自动翻页）+ `docx/v1/documents/{id}/blocks` 取块，**不用 `raw_content`**——后者把标题压成纯文本，标题层级丢失后切不出题；块按 `children` 顺序重建成 markdown，切题口径与另两条通道一致。同步走 `202 + job`（`kind=import_feishu`），`sync_state` 按 `(folder_token, doc_token)` 记 `update_time` 游标（飞书字段为 `modified_time`，毫秒），未变化的文档不消耗 API；快照中消失的文档把其 `source` 下题目置 `excluded` 并记 `missing_at`，回归时只撤销 `excluded_by_sync` 标记，人工排除不受影响。真实飞书文档需凭证实测，已用 `httpx.MockTransport` 覆盖四条 scenario。
- ~~Docker 链未实测~~ 已实测（2026-11-20，本机 Docker Desktop）：`docker build` → 独立 bridge 网络内起 PG + API → `/api/health` 200、`/api/bank/stats` total=20（启动 seed 生效）、`/api/meta` 可读、`/` 返回 index.html 且 `/assets/*.js` 200（114 KB）、深链 `/bank` 200、未注册 `/api/nope` 为 JSON 404；嵌入链路 202 → 轮询 `done`（mock provider，20/20）；无 Key 时全量重嵌落 `state=failed` 且逐条给出原因，已有向量未被破坏。构建期 `pip install` 走 `PIP_INDEX_URL` / `PIP_TIMEOUT` 构建参数（直连 PyPI 在本机会 read timeout）。
