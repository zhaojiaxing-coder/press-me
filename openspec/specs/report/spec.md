# report Specification

## Purpose

把一次面试会话的全部轮次聚合成可读、可对比的评估输出，使候选人能定位弱项并跟踪提升。本规格定义报告的生成时机、内容结构与持久化。

## Requirements

### Requirement: 报告生成时机

报告 SHALL 在会话进入 `finished` 后自动生成，MUST NOT 阻塞面试流程本身。生成失败 SHALL 允许重试（`pressme report regen <session_id>`），已生成的报告 MUST 可被同名新报告覆盖并保留历史版本。

#### Scenario: 面试结束后自动出报告

- **WHEN** 一次 12 轮面试收尾
- **THEN** 会话状态置为 `finished` 后触发生成，报告落库，前端收到「报告已生成」提示

#### Scenario: 报告重试

- **WHEN** 首次生成因 LLM 超时失败
- **THEN** 面试数据不丢，执行重试命令后报告成功生成

### Requirement: 报告内容结构

报告 MUST 包含以下部分：总分与各维度均分（准确性 / 深度 / 表达 / 真实性）、按专题聚合的强弱项清单、每轮轮次摘要（题、得分、决策）、面试官综合评语、针对性改进建议（引用具体轮次）。报告 MUST 以 Markdown 持久化到 `data/reports/<session_id>.md`，同时在库中存结构化摘要。

#### Scenario: 报告结构完整

- **WHEN** 查看一份 12 轮面试的报告
- **THEN** 报告含总分、四维度均分、至少一条弱项与一条强项、每轮摘要与综合评语，且弱项条目可回溯到具体轮次

### Requirement: 跨会话可比

报告 MUST 记录生成时间与画像版本，使同一候选人的多次面试可按时间对比。系统 SHOULD 提供 `pressme report list` 输出历史会话的维度分数表，便于观察趋势。

#### Scenario: 两次面试的维度对比

- **WHEN** 同一用户相隔一周完成两次面试
- **THEN** `report list` 输出两行的维度分数表，可直接看出「深度」维度是否提升

### Requirement: 失败轮次的透明呈现

标记为 `evaluation_failed` 的轮次 MUST 在报告中单独列出并说明「该轮评估缺失，未计入均分」，禁止静默丢弃或按满分计入。

#### Scenario: 含失败轮的报告

- **WHEN** 一份报告对应的会话中有 1 轮评估失败
- **THEN** 该轮出现在「数据缺失」小节，均分计算明确排除该轮
