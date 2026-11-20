# press-me · 项目上下文

## 一句话定位

press-me 是一个**技术面试模拟器**：把个人简历与技术题库灌进去，AI 面试官据此出题、评估回答、决定追问或换题，面试结束输出维度评分与弱项报告。目标用户是作者本人（校招后端/全栈方向），公开仓库只含代码与示例数据。

## 为什么做这个项目

1. **真实需求**：作者处于秋招周期，已整理约 600-800 题技术语料（本地 md/xml + 飞书 21 篇专题 + 外部收藏题库），缺少一个能基于这些资料「逼问」自己的工具。
2. **差异化**：市面 mock interview 工具多为通用聊天式，不接个人语料、不追问答细节、不给可度量的评分。press-me 的三个立身点：
   - 语料驱动：问题与追问锚定在用户自己的题库与简历项目上，而非通用八股；
   - 追问机制：基于回答质量的结构化决策（模糊→追问细节，错误→纠正，答透→加深），这是面试体验的核心；
   - 可度量：每次面试产出维度评分与弱项清单，可跨会话对比。

## 技术约束

| 约束 | 决定 | 理由 |
|---|---|---|
| Python 版本 | 3.12 | 类型语法与性能；作者主力语言之一，秋招目标岗位含 Python |
| Web 框架 | FastAPI + SSE | 面试对话是长回合流式场景，SSE 比 WebSocket 轻，比轮询实时 |
| 存储 | PostgreSQL 16 + pgvector + SQLAlchemy 2.0 | 向量列原生支持（简历技能 ↔ 题库语义匹配）；Docker Compose 单命令部署，单人项目运维成本可接受 |
| 检索 | 混合检索：自实现 BM25 + pgvector 向量 + RRF 融合 | BM25 保术语精确匹配，向量补语义关联（「JVM 调优」↔「GC 算法」关键词不重叠）；千题量级仍轻量 |
| LLM | provider 抽象，默认 DashScope（Qwen），可切本地 Ollama | 复用作者 aether-ai 的集成经验；可插拔保证不锁死单一 API |
| 测试 | pytest + LLM 录放 mock | 单测不依赖真实 API 调用，CI 可离线跑 |
| 前端 | Vue 3 + Vite + TypeScript（Pinia / Vue Router / ECharts，不引组件库） | 视图从 1 个增至 5 个（面试 / 报告 / 题库 / 画像 / 会话列表），手写状态与路由的成本已超过构建链成本；TS 为作者指定；复用 campus-errand 的 Vue 3 经验，学习成本近零 |
| 前端交付 | 构建产物落 `src/pressme/web/dist/`，由 FastAPI 静态挂载；产物不进 git | 单容器部署，运行时不引 Node；未构建时 `/` 返回构建提示页而非 404 |
| 语料边界 | 真实语料（简历、外部题库原文）一律 .gitignore | 版权合规 + 隐私；仓库只含代码 + 20 条自写示例题 |

## 扩展点设计（硬约束）

本项目按「核心稳定、边缘可插拔」原则分层。以下扩展点 MUST 通过新增文件 + 注册实现，**禁止**修改核心引擎代码。后续加新东西时，先对照本表找到对应扩展点。

| # | 扩展点 | 位置 | 契约 | 新增一个 X 的成本 |
|---|---|---|---|---|
| 1 | LLM 供应商 | `src/pressme/llm/` | `LLMProvider` 协议（见 llm-provider 规格） | 1 个文件 + 注册表登记 |
| 2 | 语料来源 | `src/pressme/bank/ingest/` | `Importer` 协议：`parse(source) -> ParseOutcome`（两层失败语义） | 1 个文件 + 注册表登记 |
| 3 | 面试策略 | `src/pressme/engine/strategies/` | `Strategy` 协议：`next_question` / `follow_up` | 1 个文件 + 配置注册 |
| 4 | 面试类型 | `src/pressme/engine/types/` | 类型定义 + prompt 模板（当前仅 `technical`） | 1 个定义 + 1 个模板 |
| 5 | 评分维度 | `config/rubric.yaml` | rubric 维度为配置驱动，非代码硬编码 | 改配置，零代码 |
| 6 | 存储后端 | `src/pressme/core/db.py` | SQLAlchemy + session_scope（不引入 repository 中间层） | 换连接串即可（目标 PostgreSQL + pgvector） |
| 7 | API 功能面 | `src/pressme/<能力>/router.py` | FastAPI router 按能力拆分，`api/` 只做组合根 | 1 个 router 文件 + 挂载 |
| 8 | 报告导出格式 | `src/pressme/report/renderers/` | 渲染器协议（当前 Markdown） | 1 个渲染器文件 |
| 9 | Embedding 供应商 | `src/pressme/embedding/` | `EmbeddingProvider` 协议（见 embedding-provider 规格）：`embed(texts) -> list[vector]`，维度由 provider 声明（默认 DashScope `text-embedding-v3` 1024 维，可切本地 Ollama） | 1 个文件 + 注册表登记 |
| 10 | 前端视图 | `frontend/src/views/` | 每个视图 = 1 个 `.vue` + 1 条路由；数据一律来自 API | 1 个视图文件 + 1 条路由 |

> 表中位置即代码位置（域优先结构 2026-11-21 落地）；完整树见 `docs/architecture.md` §4，依赖方向由 `tests/test_structure.py` 守护。

**反模式（明确禁止）**：在 `session.py` / `grader.py` 里写具体选题规则、在引擎里 import 供应商 SDK、在代码里硬编码评分维度名。这三处出现具体业务细节即视为架构退化。

## 范围边界（明确不做的）

- **不做通用爬虫**：外部题库通过「一次性离线导入」进入本地库，运行时绝不抓取第三方网站（反爬、版权、稳定性三重风险）。
- **不做 HR/行为面**：本期只做技术面（八股追问 + 简历项目深挖）。飞书同步仍全量拉取语料，但 HR 面文档经排除标记（question-bank 规格「题目排除标记」）后不参与出题。
- **不做多用户/账号体系**：单人本地工具，无登录。
- **不做移动端与深色模式**：前端以桌面宽屏（≥1024px）为唯一目标，不做响应式断点、PWA、离线缓存与主题切换。
- **前端不承载业务口径**：均分、总分、强弱项阈值只由后端计算并下发，前端不得重算——口径双写比不写更危险。
- **不做 RAG 式文档问答**：检索结果用于「选题」而非「喂给 LLM 生成答案」。向量检索的职责限定在简历技能点 ↔ 题库语义匹配（契约见 question-bank 规格），不建设通用问答、摘要等生成型能力。

## 术语表

| 术语 | 含义 |
|---|---|
| Question | 题库中的一道题：题干、参考答案、标签（专题/难度）、来源 |
| Profile | 从简历解析出的候选人画像：技能列表、项目列表（名称/职责/技术栈/亮点） |
| Session | 一次面试会话：由 Profile 选题策略驱动，含多轮 Q&A |
| Turn | 一轮问答：面试官提问 → 候选人回答 → 评估与决策。追问也是 Turn，但不计入主问题数上限 |
| 主问题 | 非追问的新题。会话上限（`PRESSME_MAX_QUESTIONS`，默认 12）按主问题数计，追问每父题 ≤3 层 |
| Follow-up | 面试官基于当前回答的追问（细节/原理/场景变体） |
| Rubric | 评分维度结构，`config/rubric.yaml` 配置驱动，默认四维：准确性、深度、表达、真实性，各 1-5 分 |
| Verdict | 单轮评估的结构化结论：分数 + 决策（追问/换题/结束）+ 理由 |
| Corpus | 本地语料库：导入的题目集合，与代码分离存放 |
| Embedding | 题目的向量表示，维度由 EmbeddingProvider 声明（默认 DashScope `text-embedding-v3` = 1024），存于 pgvector `vector` 列，用于语义召回 |
| RRF | Reciprocal Rank Fusion：多路检索结果按排名倒数加权融合（`score = Σ 1/(k+rank)`，k=60），免分数归一化 |
| 构建产物 | `npm run build` 输出到 `src/pressme/web/dist/` 的静态文件（`index.html` + `assets/`），不进 git，由 FastAPI 挂载于 `/` |
