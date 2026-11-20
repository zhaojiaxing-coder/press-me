# press-me 架构设计

## 1. 总体分层

```
┌─────────────────────────────────────────────────────┐
│ 前端层  frontend/（Vue 3 + TS + Vite）                │
│         └ build → src/pressme/web/dist/ → 挂载于 /      │
├─────────────────────────────────────────────────────┤
│ 接入层  cli.py（Typer）  ·  api/routes.py（FastAPI+SSE）│
├─────────────────────────────────────────────────────┤
│ 引擎层  engine/session.py（状态机）                    │
│         engine/grader.py（rubric 评估）                │
│         engine/strategies/（出题与追问，可插拔）         │
│         engine/types/（面试类型，可插拔）                │
│         engine/report/（报告渲染，可插拔）               │
├─────────────────────────────────────────────────────┤
│ 能力层  ingest/（三通道导入）  retrieve/（混合检索）     │
│         resume（画像）                                │
├─────────────────────────────────────────────────────┤
│ 抽象层  llm/base.py（LLMProvider 协议）               │
│         llm/dashscope.py · llm/ollama.py · llm/mock.py│
│         embedding/base.py（EmbeddingProvider 协议）     │
│         embedding/dashscope.py · embedding/ollama.py   │
├─────────────────────────────────────────────────────┤
│ 数据层  db.py（SQLAlchemy models + repository）        │
│         PostgreSQL 16 + pgvector（Docker Compose）     │
└─────────────────────────────────────────────────────┘
```

依赖方向严格自上而下：引擎层可依赖能力层与抽象层，**反向依赖为零**。能力层之间不互相 import（ingest 不 import engine）。前端只经 HTTP/SSE 与后端交互：不 import 任何 Python 侧代码，不持有供应商密钥，不重算评分口径。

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
              ↑ 失败不阻塞导入：该题退化为仅 BM25 可召回，记录失败原因
```

### 选题流（检索如何进入面试）

```
Profile.skills ─┐
查询上下文 ─────┼→ retrieve/hybrid.py → 候选题（top 20）→ strategies 消费
                │   BM25 ∥ pgvector 向量 → RRF 融合 → content_hash 去重
                └
```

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
| 检索 | 混合检索：BM25 + pgvector 向量 + RRF 融合 | BM25 保术语精确匹配；向量补语义关联（「JVM 调优」→「GC 算法」关键词不重叠）；RRF 免分数归一化 | 纯 BM25：语义关联题召回不到；纯向量：术语题（「MVCC」）精度差；Qdrant/Milvus：千题量级引独立服务属过度工程 |
| 对话传输 | SSE | 单向流式、断线可重连、比 WS 轻 | WebSocket：面试无需双向高频，WS 徒增复杂度 |
| LLM 调用 | 协议 + 录放 mock | 单测离线、CI 无密钥、可换供应商 | 直连 SDK：锁死供应商，测试发真实请求 |
| 状态持久化 | PostgreSQL + 显式状态机 | 中断可恢复；状态迁移可单测；与 pgvector 同库，向量与业务数据免双源同步 | 内存态：进程一死面试全丢 |
| 简历隐私 | 本地解析，原文不进库 | 简历是敏感数据，.gitignore 硬边界 | 调云端解析 API：隐私红线 |
| 语料版权 | 离线一次性导入 | 第三方题库原文不进仓库 | 运行时爬取：反爬/版权/稳定性 |
| 前端 | Vue 3 + Vite + TS 单页应用，构建产物由 FastAPI 静态挂载 | 视图从 1 个增至 5 个（面试 / 报告 / 题库 / 画像 / 会话列表），流式状态、路由与图表用框架表达的成本低于手写；TS 为作者指定，Vue 3 有存量经验；产物是纯静态，运行时不引 Node | 原生 JS 单页（原方案，已弃用：5 视图手写状态与路由的维护成本高于构建链）；Nuxt/Next SSR（本地单用户无收益，多一层 Node 服务）；Element Plus 等组件库（界面以自定义聊天/报告布局为主，样式覆盖成本不划算）；Svelte（产物更小，但无存量经验、招聘信号弱） |
| 前端流式 | `fetch` + `ReadableStream` 解析 `text/event-stream` | 回答经 `POST` 提交，`EventSource` 只支持 GET，无法承载；可携带请求体与自定义头 | `EventSource` + 答案塞 URL（长度与语义都不合适）；WebSocket（面试无需双向高频） |

## 4. 扩展点与新增路径

按 `openspec/project.md` 扩展点表的落地结构。**以下为目标结构**：当前为规格阶段骨架，协议与注册表已就位（`llm/base`、`ingest/base`、`strategies/base`、`types/base`、`report/base`），具体实现待按规格落地；存储暂为 SQLite，迁移见 §6。

```
src/pressme/
├── llm/
│   ├── base.py            # LLMProvider 协议 + LLMError + 注册表
│   ├── dashscope.py       # 默认实现
│   ├── ollama.py          # 本地实现
│   └── mock.py            # 录放 mock（测试用）
├── ingest/
│   ├── base.py            # Importer 协议 + 注册表
│   ├── local_file.py      # md/xml
│   ├── feishu_doc.py      # 飞书增量同步
│   └── web_url.py         # URL 一次性导入
├── engine/
│   ├── session.py         # 状态机（不含任何具体选题规则）
│   ├── grader.py          # rubric 评估（维度从 config 读）
│   ├── strategies/
│   │   ├── base.py        # Strategy 协议
│   │   └── skill_first.py # 默认策略
│   ├── types/
│   │   ├── base.py        # InterviewType 定义
│   │   └── technical.py   # 技术面（当前唯一实现）
│   └── report/
│       ├── base.py        # 渲染器协议
│       └── markdown.py    # Markdown 渲染
├── embedding/
│   ├── base.py            # EmbeddingProvider 协议 + 注册表
│   ├── dashscope.py       # 默认实现（text-embedding-v3，1024 维）
│   ├── ollama.py          # 本地实现
│   └── mock.py            # 确定性 mock（hash 派生固定向量，测试用）
├── retrieve/
│   ├── bm25.py            # 关键词通道（中文 bigram + ASCII 按词，无外部依赖）
│   ├── vector.py          # 向量通道（pgvector 余弦）
│   └── hybrid.py          # RRF 融合 + content_hash 去重 + 降级
├── api/routes.py          # router 挂载点
├── web/                   # 前端静态根
│   └── dist/              #   构建产物（不进 git）；缺失时返回构建提示页
└── db.py                  # models + repository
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

**新增一个 LLM 供应商**：`llm/` 加一个实现文件 → `base.py` 注册表加一行 → `.env.example` 补说明。引擎零修改。
**新增一个 Embedding 供应商**：`embedding/` 加一个实现 → `base.py` 注册表加一行。检索与引擎零修改。
**新增一种语料来源**：`ingest/` 加一个实现 → `cli.py` 加一个子命令。下游检索零修改。
**新增一种面试策略/类型/报告格式**：同理，均为「1 文件 + 1 注册」。
**新增一个前端视图**：`frontend/src/views/` 加一个 `.vue` → `router.ts` 加一行路由 → 侧栏加一个入口。后端零修改，口径仍来自 API。

## 5. 测试策略

| 层 | 测试方式 | 网络 |
|---|---|---|
| 导入解析 | fixtures 样本文件（md/xml；HTML 待 URL 通道）→ 断言 Question 字段与两层失败语义（已实现） | 否 |
| 检索 | 候选集 + 固定 vector_scores → 断言 BM25 排序、RRF 融合、content_hash 去重与降级（已实现）；MockEmbeddingProvider 双通道用例待 embedding-provider | 否 |
| 嵌入 | MockEmbeddingProvider（hash 派生确定性向量）→ 断言批量顺序、维度一致性校验、失败降级 | 否 |
| 面试引擎 | MockProvider 录放 → 断言状态迁移、兜底规则（追问上限/主问题上限/不重题/耗尽收尾） | 否 |
| 报告 | 构造 turns → 断言结构与失败轮排除 | 否 |
| API | FastAPI TestClient + mock provider | 否 |
| 前端 | Vitest 单测。现状：仅 SSE 分帧器（chunk 截断 / 多帧同包，`sse.test.ts`）；目标补齐：IME 组合态、禁用条件、组件测试渲染报告/会话只读契约字段（缺口见 docs/todo.md） | 否 |

测试基线原则（分阶段）：现阶段用例门槛为 smoke——服务可启动（`/api/health` 200）与跨通道去重规范（`content_hash` 拼接）。引擎与检索落地后，每条「兜底规则」（追问上限随配置、主问题上限、evaluation_failed 不中断且不计均分、嵌入失败降级 BM25、会话内不重题、题库耗尽收尾、excluded 题不召回）必须有对应用例，缺一条即视为该能力未完成；对声称的守卫，变异测试验证（种假违规 → 测试翻红）。

> 文档层与产品层待办（不在本清单重复）见 [docs/todo.md](todo.md)。
>
> 题库剩余差距：飞书增量同步与外部 URL 导入；向量通道已实现（`retrieve/vector.py` 进程内余弦 + RRF 融合），但缺 EmbeddingProvider 产出 query 向量；嵌入触发入口契约已定稿（202 + `GET /api/bank/jobs/{id}`）；PostgreSQL/pgvector 迁移。

## 6. 部署形态与实现状态

**目标形态**：单人本地工具，`docker compose up` 一键起 API + PostgreSQL/pgvector 两服务，PG 数据落盘卷；前端在 Dockerfile 多阶段构建中由 `node:22-slim` 编译为静态产物，运行镜像只含 Python，不引 Node 运行时。CI：Gitee GO 跑 ruff + mypy --strict + pytest（全离线，LLM 走录放 mock、嵌入走确定性 mock，不调真实 API）。

**当前骨架与目标的差距**（实现 question-bank 时一并收口，此前部署文件不代表目标形态）：

- 存储仍为 SQLite：`db.py` 写死 `sqlite:///`、`config.py` 只有 `db_path`；需改为 `PRESSME_DB_URL` 可配、默认 PostgreSQL。`Question` 已补 `excluded` / `embedding` / `embedded_at`；`embedding` 为 JSON 文本、检索在进程内算余弦，迁移 pgvector 时改 `vector` 列与 `<=>` 查询；
- 结构变更不做数据迁移：旧库一律视为脏数据，`make reset-db` 重建；`init_db()` 启动时校验关键列并给出该指示；
- `docker-compose.yml` 现为单服务、`Dockerfile` 用 `PRESSME_DB_PATH`，均为骨架期产物；需补 pgvector 服务并改连接串；
- ~~CLI 命令树~~ 已收缩为单一职责：只保留 `pressme import <文件|目录>`（文件系统批量，前端做不到）与 `version`；统计/检索/排除/面试/报告一律走 HTTP 与工作台，不再维护第二套入口；
- ~~`max_turns` 更名 `max_questions`、`InterviewScore` 四固定列改 JSON~~ 已收口：配置字段与模型均跟随 `config/rubric.yaml`（扩展点 #5 的「改配置零代码」由此成立）。
- ~~前端骨架页未挂载、`GET /` 404~~ 已收口：`frontend/`（Vue 3 + TS）构建产物由 FastAPI 挂载，未构建时 `/` 返回提示页，深链回落与 `/api` 优先级均有回归用例；骨架页已删除。
