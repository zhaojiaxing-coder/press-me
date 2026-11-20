# press-me 架构设计

## 1. 总体分层

```
┌─────────────────────────────────────────────────────┐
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

依赖方向严格自上而下：引擎层可依赖能力层与抽象层，**反向依赖为零**。能力层之间不互相 import（ingest 不 import engine）。

## 2. 核心数据流

### 导入流（一次性，离线）

```
本地 md/xml ─┐
飞书 docx  ──┼→ Importer.parse() → Question（统一 schema）→ db
外部 URL   ─┘         ↑ 三通道同契约，新增来源不改下游
```

### 嵌入流（导入后自动触发，可手动 `pressme embed` 补跑）

```
Question → EmbeddingProvider.embed() → pgvector vector 列（1024 维）
              ↑ 失败不阻塞导入：该题退化为仅 BM25 可召回，日志留痕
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
  → grader.py：LLMProvider.chat(json_mode=True) → Verdict JSON
  → strategies[default].follow_up / next_question（消费 Verdict）
  → SSE 推流：feedback（评估文字）→ done（verdict + 下一动作）
     question 事件仅用于开场首题与中断恢复重发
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
| 前端 | 单页 HTML 原生 JS | 与 one-life 风格一致，零构建链 | Vue/React：单人工具引入构建链不值 |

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
└── db.py                  # models + repository
config/rubric.yaml         # 评分维度与强弱项阈值（扩展点 #5，配置驱动）
```

**新增一个 LLM 供应商**：`llm/` 加一个实现文件 → `base.py` 注册表加一行 → `.env.example` 补说明。引擎零修改。
**新增一个 Embedding 供应商**：`embedding/` 加一个实现 → `base.py` 注册表加一行。检索与引擎零修改。
**新增一种语料来源**：`ingest/` 加一个实现 → `cli.py` 加一个子命令。下游检索零修改。
**新增一种面试策略/类型/报告格式**：同理，均为「1 文件 + 1 注册」。

## 5. 测试策略

| 层 | 测试方式 | 网络 |
|---|---|---|
| 导入解析 |  fixtures 样本文件（md/xml/HTML）→ 断言 Question 字段 | 否 |
| 检索 | 种子题库 + mock embedding（固定向量）→ 断言两通道排序、RRF 融合、去重与降级行为 | 否 |
| 嵌入 | MockEmbeddingProvider（hash 派生确定性向量）→ 断言批量顺序、维度一致性校验、失败降级 | 否 |
| 面试引擎 | MockProvider 录放 → 断言状态迁移、兜底规则（追问上限/主问题上限/不重题/耗尽收尾） | 否 |
| 报告 | 构造 turns → 断言结构与失败轮排除 | 否 |
| API | FastAPI TestClient + mock provider | 否 |

测试基线原则：每条「兜底规则」（追问 ≤3 层、主问题上限、evaluation_failed 不中断、嵌入失败降级 BM25、会话内不重题、题库耗尽收尾、excluded 题不召回）必须有对应用例；对声称的守卫，变异测试验证（种假违规 → 测试翻红）。

## 6. 部署形态与实现状态

**目标形态**：单人本地工具，`docker compose up` 一键起 API + PostgreSQL/pgvector 两服务，PG 数据落盘卷。CI：Gitee GO 跑 ruff + mypy --strict + pytest（全离线，LLM 走录放 mock、嵌入走确定性 mock，不调真实 API）。

**当前骨架与目标的差距**（实现 question-bank 时一并收口，此前部署文件不代表目标形态）：

- 存储暂为 SQLite：`db.py` 写死 `sqlite:///`，`config.py` 只有 `db_path`；需改为 `PRESSME_DB_URL` 可配、默认 PostgreSQL，`Question` 补 `embedding` / `embedded_at` / `excluded` 列；
- `docker-compose.yml` 现为单服务、`Dockerfile` 用 `PRESSME_DB_PATH`，均为骨架期产物；需补 pgvector 服务并改连接串；
- CLI 现为扁平占位命令（`import-file` / `sync` / `profile` 等），需对齐规格命令树：`import file|url`、`sync feishu`、`profile import|edit|show`、`embed`、`bank exclude|include`、`interview start|resume|end|list`、`report regen|list`；
- `config.py` 的 `max_turns` 需更名 `max_questions`（上限按主问题数计，见 interview-engine 规格）；`InterviewScore` 的四固定列需改为跟随 rubric 配置的 JSON 存储（扩展点 #5「改配置零代码」）。
