# press-me 文档

按「先跑起来，再理解设计，最后查契约」的顺序组织。

## 起步

- [Quickstart](quickstart.md)：环境、`make` 命令、无 API Key 模式、跑完一轮面试并导出报告的完整命令。
- [README](../README.md)：项目定位、对比、核心能力、FAQ、Roadmap。

## 设计

- [架构设计](architecture.md)：分层、核心数据流（导入 / 嵌入 / 选题 / 面试 / 报告）、扩展点、测试策略。
- [项目定位与扩展点](../openspec/project.md)：技术约束、扩展点契约、术语表。

## 行为契约

`openspec/specs/` 是现行行为规格（SHALL / WHEN-THEN），实现与测试以它为准：

| 规格 | 覆盖 |
|---|---|
| [question-bank](../openspec/specs/question-bank/spec.md) | 三通道导入、混合检索、排除与嵌入任务 |
| [resume-profile](../openspec/specs/resume-profile/spec.md) | 简历本地解析与画像校正 |
| [interview-engine](../openspec/specs/interview-engine/spec.md) | 会话状态机、SSE 事件、硬规则与错误语义 |
| [report](../openspec/specs/report/spec.md) | 四维聚合、强弱项、Markdown 落盘 |
| [llm-provider](../openspec/specs/llm-provider/spec.md) | Provider 协议、重试与录放 mock |
| [embedding-provider](../openspec/specs/embedding-provider/spec.md) | 嵌入协议、维度校验、降级 |
| [web-ui](../openspec/specs/web-ui/spec.md) | 前端视图、流式渲染、错误降级 |

## 协作

- [CONTRIBUTING](../CONTRIBUTING.md)：环境、代码放置、提交与隐私红线。
- [SECURITY](../SECURITY.md)：漏洞报告、威胁模型、密钥边界。
- [AGENTS](../AGENTS.md)：协作规约与硬约束（命令、测试纪律、扩展点判据）。
- [CHANGELOG](../CHANGELOG.md)：版本变更记录。

## 给 LLM 的索引

- [llms.txt](llms.txt)：项目摘要、核心概念、常用命令与关键路径，便于生成式工具快速理解本仓库。
