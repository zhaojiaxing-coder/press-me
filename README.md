# press-me · AI 模拟面试官

<p align="center">
  <b>把你的简历和题库喂给 AI，让它按你的项目追问到底。</b><br/>
  <sub>简历驱动出题 · rubric 结构化评估 · 追问决策 · 四维报告</sub>
</p>

<p align="center">
  <a href="https://github.com/zhaojiaxing-coder/press-me"><img src="https://img.shields.io/github/stars/zhaojiaxing-coder/press-me?style=flat-square&logo=github&label=Stars" alt="GitHub Stars"></a>
  <a href="https://github.com/zhaojiaxing-coder/press-me"><img src="https://img.shields.io/github/forks/zhaojiaxing-coder/press-me?style=flat-square&logo=github&label=Forks" alt="GitHub Forks"></a>
  <br/>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI--009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/pgvector--00b8a9?style=flat-square" alt="pgvector">
  <img src="https://img.shields.io/badge/Vue-3-42b883?style=flat-square&logo=vuedotjs&logoColor=white" alt="Vue">
  <img src="https://img.shields.io/badge/TypeScript--3178C6?style=flat-square&logo=typescript&logoColor=white" alt="TypeScript">
</p>

<p align="center">
  <sub><code>7 个能力规格</code> · <code>3 通道语料导入</code> · <code>4 维度评分</code> · <code>SSE 流式面试</code></sub>
</p>

---

## What is press-me

**press-me 是一个简历驱动的 AI 模拟面试官。** 它把你的简历与自有题库作为语料，按你的项目出题；回答含糊就追问细节，答错就引导纠正，答透就再深一层，最后给出准确性 / 深度 / 表达 / 真实性四维评分与可跨会话对比的弱项清单。

与通用聊天式模拟不同，press-me 的问题与追问锚定在你自己的语料上，面试循环是显式状态机，评分与反馈由同一次结构化评估产出。它是单人本地工具：无登录、无多租户，简历在本地解析，语料与密钥不出本机。

## 目录

- [工作流程](#工作流程)
- [为什么做这个项目](#为什么做这个项目)
- [与同类方案对比](#与同类方案对比)
- [核心能力](#核心能力)
- [快速开始](#快速开始)
- [测试](#测试)
- [设计原则](#设计原则)
- [边界](#边界)
- [FAQ](#faq)
- [Roadmap](#roadmap)
- [文档](#文档)

## 工作流程

```mermaid
flowchart LR
  A["简历 PDF + 自有题库"] --> B["本地解析 / 三通道导入"]
  B --> C["BM25 + pgvector 混合检索<br/>RRF 融合去重"]
  C --> D["面试状态机<br/>出题 → 评估 → 追问/换题"]
  D --> E["单次调用结构化评估<br/>分数 + 决策 + 反馈"]
  E -->|回答模糊| D
  E --> F["四维评分 + 强弱项<br/>Markdown 报告"]
  F --> G["跨会话对比<br/>弱项 → 下次重点"]
```

面试循环是显式状态机：每一轮由同一次模型调用同时产出**评分、追问决策与当轮反馈**，避免「分数与反馈口径打架」。追问深度、主问题数、题库耗尽三条硬规则在状态机层兜底，优先于模型决策。

## 为什么做这个项目

市面上的 mock interview 工具大多是通用聊天式：不接你的个人语料、不追问答细节、不给可度量的反馈。press-me 的三个立身点：

- **语料驱动** —— 问题与追问锚定在你自己的题库与简历项目上，而不是通用八股随机抽题；
- **追问机制** —— 面试体验的核心是被追问：回答模糊则追问细节，答错则纠正引导，答透则加深一层，由结构化评估驱动决策；
- **可度量** —— 每场面试产出四维度评分（准确性 / 深度 / 表达 / 真实性）与弱项清单，可跨会话对比。

## 与同类方案对比

| 方案 | 出题依据 | 追问 | 评估口径 | 数据边界 |
|---|---|---|---|---|
| 通用聊天式模拟 | 通用八股，随机抽题 | 依赖模型自由发挥，深度不可控 | 主观对话，无统一 rubric | 对话内容进入第三方服务 |
| 题库刷题 / 面经 | 固定题目列表 | 无 | 对错或自评 | 题目来自平台 |
| **press-me** | **你的简历项目 + 自有题库** | **显式状态机：模糊追问、错误纠正、答透加深，追问 ≤3 层** | **同一次结构化评估产出四维分数 + 弱项** | **简历本地解析，语料与密钥不出本机** |

## 核心能力

| 模块 | 能力 | 实现 |
|---|---|---|
| 题库管理 | 三通道导入 → 统一 schema → BM25 + pgvector 混合检索（RRF 融合） | 本地 md/xml、外部 URL、飞书文件夹；增量同步、排除标记、异步嵌入（202 + 轮询） |
| 简历画像 | PDF 本地解析 → 技能 + 项目结构，支持人工校正 | 本地 pypdf 提取、`/api/profiles` 导入 / 查询 / PATCH；无画像时降级为通用题库模式 |
| 面试引擎 | 显式状态机（可中断恢复）+ 结构化评估 + 可插拔策略 | 画像选题信号、追问≤3 层、主问题≤12、题库耗尽收尾、SSE 事件顺序 feedback → done → question |
| 面试报告 | 维度均分、专题强弱项、逐轮摘要、改进建议 | 权重取自 rubric 配置；失败轮单独列出且不计均分；Markdown 落盘 + 结构化快照 |
| 面试工作台 | Vue 3 + TS 单页 | 流式对话、会话恢复、报告雷达与逐轮回看、题库与画像管理 |
| LLM 抽象 | Provider 协议 + DashScope / Ollama / 录放 mock | 引擎只面向协议；测试全离线，CI 无需密钥 |
| 嵌入抽象 | EmbeddingProvider 协议 + 双实现 + 确定性 mock | 维度一致性校验；导入后自动嵌入可配置；HNSW 召回实测 |

## 快速开始

```bash
git clone https://github.com/zhaojiaxing-coder/press-me.git
cd press-me
make pg-up     # 起 PostgreSQL 16 + pgvector（docker）
make setup     # 建环境 + 灌 20 条示例题（无需 API Key，也不需要 Node）
make web       # 构建前端工作台（需 Node 22+；跳过则首页显示构建提示页，不是 404）
make serve     # http://localhost:8000
```

启动后即可在工作台完成：题库导入 / 统计 / 排除 / 检索、画像 PDF 导入与 JSON 校正、完整面试（出题 → 回答 → 追问 → 收尾）与四维报告。

配置模型供应商：

```bash
cp .env.example .env
# 编辑 .env：PRESSME_LLM_PROVIDER=dashscope + PRESSME_DASHSCOPE_API_KEY=...
# 或接本地模型：PRESSME_LLM_PROVIDER=ollama
# 未配置 Key 时接口仍可运行，但评估轮会标 evaluation_failed 并以换题继续
```

改前端时用开发服务器（`:5173`，`/api` 代理到 `:8000`，无需重启后端）：

```bash
make web-dev
```

导入你自己的语料（**真实语料只落本地库，不进仓库**）：

```bash
pressme import ~/agent-interview/            # 目录递归，md/xml 一起导入
pressme import ~/agent-interview/JVM必会.md   # 也可以只导一个文件
```

## 测试

```bash
make ci            # ruff + mypy --strict + pytest + vue-tsc + vitest + wheel
.venv/bin/pytest -q
```

- **全离线**：LLM 走录放 mock / FakeLLM，嵌入走确定性 mock，无网络、无密钥；
- **兜底规则各一条用例**：追问上限、主问题上限、`evaluation_failed` 不中断、会话内不重题、题库耗尽收尾、`excluded` 不召回；
- **报告口径**：权重加权、强弱项阈值 3.0 / 4.0、样本不足、失败轮排除、重生成归档均有断言。

## 设计原则

1. **核心稳定，边缘可插拔** —— LLM 供应商、语料来源、面试策略、面试类型、报告格式均为「新文件 + 注册」式扩展，核心引擎零修改（见 `openspec/project.md` 扩展点表）。
2. **语料与代码分离** —— 仓库只含代码与自写示例题；真实语料（简历、第三方题库原文）是版权与隐私红线，一律本地存放。
3. **口径只由后端计算** —— 均分、总分、强弱项阈值只由后端下发，前端不重算；换 rubric 配置不需要重新构建前端。

## 边界

- **只做技术面**：八股追问 + 简历项目深挖；HR / 行为面经排除标记后不参与出题。
- **单人本地工具**：无登录、无多租户、无云端简历解析。
- **不做通用爬虫**：外部题库一次性离线导入，运行时绝不抓取第三方网站。
- **不做移动端与深色模式**：前端以桌面宽屏为唯一目标。
- **不做 RAG 文档问答**：检索只用于选题，不把题库原文喂给 LLM 生成答案。

## FAQ

**Q：面试状态机怎么工作？**
A：每一轮是一次显式状态迁移。模型在同一次调用里返回分数、决策与反馈；状态机根据决策继续追问、换题或收尾。追问 ≤3 层、主问题 ≤12、题库耗尽收尾三条硬规则在状态机层兜底，优先于模型决策。SSE 固定按 `feedback → done → question` 返回。

**Q：四维评分怎么算？**
A：准确性 / 深度 / 表达 / 真实性各维度按 rubric 配置的权重加权求均分；失败轮（`evaluation_failed`）单列且不计均分；专题强弱项用阈值 3.0 / 4.0 判定，样本不足时标注而不是硬下结论。均分与阈值只由后端计算，前端不重算。

**Q：没有 API Key 能跑吗？**
A：能。题库导入、检索、会话创建与报告骨架都可运行；未配置模型时评估轮会标 `evaluation_failed` 并换题继续。测试全部使用录放 mock，不需要密钥与网络。

**Q：支持哪些模型？**
A：通过 `LLMProvider` / `EmbeddingProvider` 协议接入 DashScope（默认）与 Ollama；新增供应商是「新文件 + 注册表登记」，核心引擎零修改。

**Q：简历和题库数据会上传吗？**
A：不会。简历在本地用 pypdf 解析；题库与简历原文只落本地数据库，不进入仓库、不进入云端。真实语料在 `.gitignore` 内，仓库只含代码与自写示例题。

**Q：为什么用 PostgreSQL + pgvector 而不是 SQLite？**
A：检索需要向量索引（HNSW）与 BM25 共存的混合通道，存储统一为 PostgreSQL 16 + pgvector 单栈，避免双存储的一致性成本。结构变更按破坏性变更处理：`make reset-db` 重建。

**Q：能接自己的题库吗？**
A：可以。支持本地 md/xml、外部 URL、飞书文件夹三通道导入；按 `content_hash` 去重，可标记排除，导入后自动嵌入（可关闭）。

## Roadmap

- [ ] 面试类型扩展：系统设计、算法专场（现有扩展点已预留 `engine/types/`）
- [ ] 更多报告格式：JSON / HTML 导出（`report/renderers/` 可插拔）
- [ ] 跨会话弱项趋势对比
- [ ] LLM 评分校准：用人工标注集评估分数一致性
- [ ] 前端体验：报告深链与历史对比视图
- [ ] 文档站：架构与规格的静态站点

欢迎在 issue 里讨论优先级；实现类提案请先走 `openspec/changes/`。

## 文档

| 文档 | 内容 |
|---|---|
| [docs/quickstart.md](docs/quickstart.md) | 从零起服务、无 Key 模式、跑完一轮面试并导出报告 |
| [docs/README.md](docs/README.md) | 文档索引（起步 / 设计 / 规格 / 协作） |
| [openspec/project.md](openspec/project.md) | 项目定位、技术约束、**扩展点设计**、术语表 |
| [docs/architecture.md](docs/architecture.md) | 分层架构、数据流、设计决策、测试策略与实现状态 |
| [openspec/specs/](openspec/specs/) | 7 个能力规格（现行行为契约，SHALL/WHEN-THEN），含前端 [web-ui](openspec/specs/web-ui/spec.md) |
| [AGENTS.md](AGENTS.md) | 协作规约与硬约束 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 本地开发、代码放置、提交与隐私红线 |
| [SECURITY.md](SECURITY.md) | 漏洞私下报告、威胁模型与密钥边界 |
| [CHANGELOG.md](CHANGELOG.md) | 版本变更记录 |
| [docs/llms.txt](docs/llms.txt) | 面向 LLM 的项目摘要与关键路径 |

## License

[MIT](LICENSE)
