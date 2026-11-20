# report Specification

## Purpose

把一次面试会话的全部轮次聚合成可读、可对比的评估输出，使候选人能定位弱项并跟踪提升。本规格定义报告的生成时机、内容结构与持久化。

## Requirements

### Requirement: 报告生成时机

报告 SHALL 在会话进入 `finished` 后自动生成，MUST NOT 阻塞面试流程本身。生成失败 SHALL 允许重试（`POST /api/sessions/{id}/report/regen`）。重新生成时，旧报告 MUST 先归档到 `data/reports/history/<session_id>.<UTC 时间戳>.md`，再覆盖当前报告 `data/reports/<session_id>.md`；库中结构化摘要保留最新一份。

#### Scenario: 面试结束后自动出报告

- **WHEN** 一次面试收尾（达到主问题上限或主动结束）
- **THEN** 会话状态置为 `finished` 后触发生成，报告落库，前端收到「报告已生成」提示

#### Scenario: 报告重试

- **WHEN** 首次生成因 LLM 超时失败
- **THEN** 面试数据不丢，调用重试接口后报告成功生成

#### Scenario: 重新生成保留历史

- **WHEN** 对已有报告的会话调用 `POST /api/sessions/{id}/report/regen`
- **THEN** 旧版完整保留在 `history/` 目录，当前路径为新版，两版均可读

### Requirement: 报告内容结构

报告 MUST 包含以下部分：总分与各维度均分（维度跟随 rubric 配置，默认准确性 / 深度 / 表达 / 真实性）、按专题聚合的强弱项清单、每轮轮次摘要（题、得分、决策）、面试官综合评语、针对性改进建议（引用具体轮次）。强弱项判定阈值由 rubric 配置驱动：专题维度均分 < 3.0 判弱项，≥ 4.0 判强项（默认值，可配置）；强弱项条目 MUST 可回溯到具体轮次。

总分 MUST 为各维度均分的加权平均（维度 `weight` 全等时等价于算术平均）；报告 MUST 记录生成时的维度权重快照，使权重调整后历史分数仍可比。

有效轮次不足 `thresholds.min_samples`（默认 3）的「专题 × 维度」MUST 归入「样本不足」小节，MUST NOT 判为弱项或强项——单题均值的噪声大于信号。

报告 MUST 汇总本场 token 用量（input/output 合计，估算轮次可辨识），使单场费用可核对。题库耗尽收尾的会话 MUST 标注「题库覆盖不足」与实际覆盖题数。报告 MUST 以 Markdown 持久化到 `data/reports/<session_id>.md`，同时在库中存结构化摘要。

报告渲染 MUST 经 `ReportRenderer` 协议完成（默认 Markdown）；新增导出格式 = 新渲染器文件 + 注册，聚合逻辑零修改（扩展点见 project.md）。

#### Scenario: 报告结构完整

- **WHEN** 查看一份出满 12 道主问题的面试报告
- **THEN** 报告含总分、各维度均分、至少一条弱项与一条强项、每轮摘要与综合评语，且弱项条目可回溯到具体轮次

#### Scenario: 强弱项按阈值判定

- **WHEN** 某专题「深度」均分 2.5、「准确性」均分 4.5
- **THEN** 该专题深度列入弱项、准确性列入强项，条目引用对应轮次

### Requirement: 跨会话可比

报告 MUST 记录生成时间、`profile_id` 与生成时的画像快照（skills / projects JSON），使同一候选人的多次面试可按时间对比，且不受画像后续编辑影响。系统 SHOULD 提供 `GET /api/reports` 输出历史会话的维度分数表（`ReportSummary[]`），便于观察趋势。

#### Scenario: 两次面试的维度对比

- **WHEN** 同一用户相隔一周完成两次面试
- **THEN** `GET /api/reports` 输出两行的维度分数表，可直接看出「深度」维度是否提升

#### Scenario: 画像编辑不影响历史报告

- **WHEN** 两次面试之间用户校正了画像技能列表
- **THEN** 前一次报告仍展示生成时的画像快照，对比口径不被污染

### Requirement: 失败轮次的透明呈现

标记为 `evaluation_failed` 的轮次 MUST 在报告中单独列出并说明「该轮评估缺失，未计入均分」，禁止静默丢弃或按满分计入。

#### Scenario: 含失败轮的报告

- **WHEN** 一份报告对应的会话中有 1 轮评估失败
- **THEN** 该轮出现在「数据缺失」小节，均分计算明确排除该轮
## HTTP 接口

| 方法 | 路径 | 响应 |
|---|---|---|
| GET | `/api/sessions/{id}/report` | `ReportView` |
| GET | `/api/reports` | `ReportSummary[]`（按时间倒序，用于跨会话对比） |
| POST | `/api/sessions/{id}/report/regen` | `ReportView`（旧版归档到 `history/`） |

```
ReportView    = {session_id, generated_at, profile_snapshot, weights,
                 total, dimensions[{key, display, mean, weight}],
                 topics[{topic, dimensions{}, weak[], strong[], insufficient[], samples}],
                 turns[{turn_index, question, scores?, decision}],
                 comments, suggestions[{text, turn_index?}],
                 missing_turns[], coverage{asked, exhausted},
                 tokens{input, output, estimated_turns[]}}
ReportSummary = {session_id, generated_at, total, dimensions{key: mean}}
```

报告未生成时返回 404 `{detail: "报告未生成"}`；生成中返回 202 `{state: "generating"}`。
