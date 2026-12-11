# Changelog

本项目的重要变更记录在此。格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本。

## [Unreleased]

## [0.1.0] - 2026-12-09

首个可运行版本：从简历与自有题库出发，完成一场可中断恢复的 AI 技术面，并产出四维报告。

### Added

- **面试引擎**：显式状态机（`engine/session.py`）驱动 出题 → 评估 → 追问/换题 → 收尾；SSE 固定事件顺序 `feedback → done → question`；追问 ≤3 层、主问题 ≤12、题库耗尽收尾三条硬规则在状态机层兜底。
- **结构化评估**：单次模型调用同时产出分数、追问决策与当轮反馈（`engine/grader.py`）；JSON 解析失败重试至多 2 次，仍失败标 `evaluation_failed` 并换题，不中断面试。
- **四维报告**：按 rubric 权重聚合准确性 / 深度 / 表达 / 真实性，输出专题强弱项、失败轮单列、改进建议；Markdown 落盘并保留结构化快照（`report/`）。
- **题库与检索**：本地 md/xml、外部 URL、飞书文件夹三通道导入；BM25 + pgvector 混合检索，RRF 融合去重；排除标记与异步嵌入任务（202 + 轮询）。
- **简历画像**：本地 PDF 解析为技能与项目结构，支持 JSON 原地校正；无画像时降级为通用题库模式。
- **可插拔抽象**：`LLMProvider` 与 `EmbeddingProvider` 协议，DashScope / Ollama / 录放 mock 三种实现；测试全离线。
- **面试工作台**：Vue 3 + TypeScript 单页，流式对话、会话恢复、报告雷达与逐轮回看、题库与画像管理。
- **工程与规格**：7 个能力规格（`openspec/specs/`）、域优先能力包结构、依赖方向守护（`tests/test_structure.py`）、`make ci` 一条命令跑完检查。

### Changed

- 存储统一为 PostgreSQL 16 + pgvector 单栈，删除 SQLite 路径；结构变更按破坏性变更处理（`make reset-db`）。

### Security

- 简历与题库语料只落本地库，不进入仓库与云端；供应商密钥只走环境变量。
