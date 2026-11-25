# press-me

<p align="center">
  <b>把你的简历和题库喂给 AI，让它按你的项目追问到底。</b><br/>
  <sub>AI 模拟面试官 · 语料导入 → 结构化评估 → 追问决策 → 弱项报告</sub>
</p>

<p align="center">
  <a href="https://gitee.com/have-a-cup-of-java11/press-me"><img src="https://gitee.com/have-a-cup-of-java11/press-me/badge/star.svg?theme=dark" alt="Gitee Star"></a>
  <a href="https://gitee.com/have-a-cup-of-java11/press-me"><img src="https://gitee.com/have-a-cup-of-java11/press-me/badge/fork.svg?theme=dark" alt="Gitee Fork"></a>
  <br/>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI--009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/pgvector--00b8a9?style=flat-square" alt="pgvector">
  <img src="https://img.shields.io/badge/Vue-3-42b883?style=flat-square&logo=vuedotjs&logoColor=white" alt="Vue">
  <img src="https://img.shields.io/badge/TypeScript--3178C6?style=flat-square&logo=typescript&logoColor=white" alt="TypeScript">
</p>

<p align="center">
  <sub><code>7 个能力规格</code> · <code>3 通道语料导入</code> · <code>4 维度评分</code> · <code>2 类模型 Provider</code></sub>
</p>

---

## 流程

```mermaid
flowchart LR
  A["简历 PDF + 自有题库"] --> B["本地解析 / 三通道导入"]
  B --> C["BM25 + pgvector 混合检索<br/>RRF 融合去重"]
  C --> D["面试状态机<br/>出题 → 评估 → 追问/换题"]
  D --> E["结构化 rubric 评估"]
  E --> F["四维度评分 + 弱项清单<br/>Markdown 持久化"]
  E -->|回答模糊| D
```

---

## 为什么做这个项目

市面上的 mock interview 工具大多是通用聊天式：不接你的个人语料、不追问答细节、不给可度量的反馈。press-me 的三个立身点：

- **语料驱动** —— 问题与追问锚定在你自己的题库与简历项目上，而不是通用八股随机抽题；
- **追问机制** —— 面试体验的核心是被追问：回答模糊则追问细节，答错则纠正引导，答透则加深一层，由结构化评估驱动决策；
- **可度量** —— 每场面试产出四维度评分（准确性 / 深度 / 表达 / 真实性）与弱项清单，可跨会话对比。

## 功能总览

| 模块 | 能力 | 状态 |
|---|---|---|
| 题库管理 | 三通道导入 → 统一 schema → BM25 + pgvector 混合检索（RRF 融合） | 三通道导入（本地 md/xml / URL / 飞书文件夹，飞书按 `update_time` 增量）、BM25 + 向量融合、RRF 去重、排除标记、嵌入入口（202 + 轮询）均已实现 |
| 简历画像 | PDF 本地解析 → 技能 + 项目结构，支持人工校正；无画像时降级为通用题库模式 | 已实现：本地 PDF 文本提取（不调远端）、`/api/profiles` 导入 / 查询 / PATCH 原地校正、画像页 JSON 校验与 `manually_edited`；选题信号待引擎消费 |
| 面试引擎 | 显式状态机（可中断恢复）+ 结构化 rubric 评估 + 可插拔出题/追问策略 | 规格完成；协议骨架就位 |
| 面试报告 | 维度均分、专题强弱项、逐轮摘要、改进建议，Markdown 持久化 | 规格完成，待实现 |
| 面试工作台 | Vue 3 + TS 单页：会话流式对话、报告雷达与逐轮回看、题库与画像管理 | 外壳与五视图已实现；题库与画像接口已联通，面试 / 报告待落地 |
| LLM 抽象 | Provider 协议 + DashScope/Ollama 双实现 + 录放 mock，测试全离线 | 协议、错误层级、三实现与 `chat_with_retry` 均已落地；`engine/` `report/` 直接 import 供应商会被结构测试拦下 |
| 嵌入抽象 | EmbeddingProvider 协议 + DashScope/Ollama 双实现 + 确定性 mock，维度一致性校验 | 已实现：DashScope `text-embedding-v3` / Ollama 本地 / mock 离线，导入后自动嵌入可配置，维度不符报错不截断 |

## 快速开始

```bash
git clone https://gitee.com/have-a-cup-of-java11/press-me.git
cd press-me
make pg-up     # 起 PostgreSQL 16 + pgvector（docker）
make setup     # 建环境 + 灌 20 条示例题（无需 API Key，也不需要 Node）
make web       # 构建前端工作台（需 Node 22+；跳过则首页显示构建提示页，不是 404）
make serve     # http://localhost:8000
```

> 当前可体验：示例题灌入、`/api/health`、题库导入 / 统计 / 排除 / 检索、画像 PDF 导入与 JSON 校正、前端工作台外壳（五个视图可切换）。面试与报告接口尚未实现：3 个占位端点（会话创建 / 回答提交 / 报告）返回 501，未注册端点返回 JSON 404，页面一律行内提示，不伪造数据。

配置模型供应商（可选，示例题模式可用 mock 跑通全流程）：

```bash
cp .env.example .env
# 编辑 .env：PRESSME_LLM_PROVIDER=dashscope + PRESSME_DASHSCOPE_API_KEY=...
```

改前端时用开发服务器（`:5173`，`/api` 代理到 `:8000`，无需重启后端）：

```bash
make web-dev
```

导入你自己的语料（**当前可用**；真实语料只落本地库，不进仓库）：

```bash
pressme import ~/agent-interview/            # 目录递归，md/xml 一起导入
pressme import ~/agent-interview/JVM必会.md   # 也可以只导一个文件
```

其余操作都在工作台里做（`make serve` 后打开首页）：题库统计与排除、检索、画像导入、面试与报告。CLI 只负责文件系统批量，不作为第二套界面。

## 文档

| 文档 | 内容 |
|---|---|
| [openspec/project.md](openspec/project.md) | 项目定位、技术约束、**扩展点设计**、术语表 |
| [docs/architecture.md](docs/architecture.md) | 分层架构、数据流、设计决策、测试策略、**骨架与目标的差距清单（§6）** |
| [openspec/specs/](openspec/specs/) | 7 个能力规格（现行行为契约，SHALL/WHEN-THEN），含前端 [web-ui](openspec/specs/web-ui/spec.md) |
| [AGENTS.md](AGENTS.md) | 协作规约与硬约束 |

## 设计原则

1. **核心稳定，边缘可插拔** —— LLM 供应商、语料来源、面试策略、面试类型、报告格式均为「新文件 + 注册」式扩展，核心引擎零修改（见 project.md 扩展点表）。
2. **语料与代码分离** —— 仓库只含代码与自写示例题；真实语料（简历、第三方题库原文）是版权与隐私红线，一律本地存放。
3. **测试离线可复现** —— LLM 调用经协议抽象 + 录放 mock，`pytest` 不需要任何密钥。

## 当前状态

规格阶段：7 个能力规格已写完。question-bank 主体与存储底座已落地：PostgreSQL 16 + pgvector 单栈、本地 md/xml 导入、BM25 + 向量 RRF 融合、排除标记、嵌入抽象与异步嵌入入口（`pressme import` / `/api/search` / `/api/bank/embed` / `/api/meta`）。画像解析与人工校正已落地；后续按「面试引擎 → 画像选题信号 → 报告」推进；差距清单见 [docs/architecture.md §6](docs/architecture.md)。欢迎通过 Issue 交流。

## License

[MIT](LICENSE)
