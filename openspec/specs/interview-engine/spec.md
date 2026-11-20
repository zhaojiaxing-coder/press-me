# interview-engine Specification

## Purpose

定义面试会话的核心循环：从画像与题库出发出题，接收候选人回答，按 rubric 结构化评估，基于评估结论决策下一步动作（追问 / 换题 / 结束），最终收敛为一次完整面试。本规格是 press-me 的核心，状态机、评估与决策必须确定可测。

## Session Lifecycle

```
created → questioning → finished → reported
```

- `created`：会话建立，已选定 Profile（可为 null）、面试类型与初始出题策略
- `questioning`：面试进行中（提问 → 回答 → 评估 → 追问/换题循环）。`follow_up` 与 `next_question` 是 Verdict 的决策值，不是会话状态
- `finished`：达到结束条件（主问题数上限 / 候选人主动结束 / 题库耗尽 / 引擎判定覆盖足够）
- `reported`：已生成面试报告

## Requirements

### Requirement: 会话状态机

系统 SHALL 以显式状态机驱动会话，状态迁移 MUST 可持久化（PostgreSQL `sessions` / `turns` 表）。任意时刻中断进程后重启，会话 MUST 能从数据库恢复到最后状态，不丢失已完成的轮次。恢复时若最后一轮已提问但尚未作答，MUST 重发该题（SSE `question` 事件），不丢弃也不跳过。

#### Scenario: 中断恢复

- **WHEN** 一次面试进行到第 4 轮（已作答）时进程被杀掉，随后重新连接同一会话
- **THEN** 前 4 轮的提问、回答与评估完整存在，面试从第 5 轮继续

#### Scenario: 恢复未作答的当前题

- **WHEN** 会话最后一轮已提问但候选人尚未回答时进程中断，随后恢复
- **THEN** 系统重发当前问题，候选人可继续作答；已提交回答的轮次不重发

#### Scenario: 非法状态迁移

- **WHEN** 对已 `finished` 的会话再次提交回答
- **THEN** 系统拒绝该提交并返回表达「会话已结束」的错误，不产生新轮次

### Requirement: 会话管理

系统 SHALL 提供会话的启动、恢复、主动结束与历史查询：

- 启动：`POST /api/sessions`（可选参数 `interview_type` / `strategy` / `profile_id`，缺省 `technical` / `skill_first` / 最新画像），CLI 对应 `pressme interview start`；启动即通过 SSE `question` 事件发出开场白与首题；
- 恢复：`GET /api/sessions/{id}` 返回会话状态与全部已完成轮次，未作答的当前题随重连重发；CLI 对应 `pressme interview resume <id>`；
- 主动结束：`POST /api/sessions/{id}/finish`，CLI 对应 `pressme interview end <id>`；结束后按 report 规格触发报告；
- 历史：`pressme interview list` 输出会话 id、时间、类型、状态与主问题数。

#### Scenario: 缺省参数启动

- **WHEN** 未指定任何参数启动面试且库中存在画像
- **THEN** 会话以 `technical` 类型、`skill_first` 策略、最新画像创建，首题经 SSE `question` 事件发出

#### Scenario: 主动结束

- **WHEN** 候选人在第 5 道主问题后主动结束
- **THEN** 会话置 `finished`，已完成轮次保留，报告按实际轮次生成

### Requirement: 回答提交校验

提交的回答 MUST 为非空文本（去除首尾空白后长度 > 0）；空回答 MUST 被拒绝（HTTP 400）且不产生轮次、不触发评估。对非 `questioning` 状态会话的提交按状态机规则拒绝。

#### Scenario: 提交空回答

- **WHEN** 候选人提交空字符串或纯空白
- **THEN** 系统返回 400 与明确提示，会话状态与轮次不变

### Requirement: 出题策略可插拔

出题 MUST 通过策略接口完成，接口至少暴露三个方法：`next_question(session, asked_ids) -> Question | None`（新题；返回 `None` 表示题库耗尽，触发收尾）、`follow_up(session, turn, verdict) -> str | None`（追问；`None` 表示不追问）与 `closing_question(session) -> str`（收尾提问）。系统 MUST 内置默认策略 `SkillFirstStrategy`（先项目深挖、后技能八股、按画像匹配度排序），并 MUST NOT 在任何引擎核心代码中硬编码具体选题规则。

#### Scenario: 新增一套策略不改引擎

- **WHEN** 后续新增一个「压力面策略」（连续追问直到候选人答错）
- **THEN** 实现方式为新增一个策略类并在配置中注册，引擎核心文件零修改

#### Scenario: 画像模式选题

- **WHEN** Profile 含项目「校园跑腿派单系统」且题库含对应专题题
- **THEN** 默认策略的前两轮 MUST 优先从该项目相关题目中出题

#### Scenario: 通用模式选题

- **WHEN** Profile 为 null
- **THEN** 默认策略从题库中按画像缺失时的话题分布抽题，不出项目深挖题

### Requirement: 不重复出题与题库耗尽收尾

同一会话内策略 MUST NOT 重复选取已出过的题（含追问的父题）；`asked_ids` 由引擎维护并传入策略。当候选题耗尽（策略返回 `None`）时，引擎 MUST 提前收尾：输出收尾提问、置 `finished`，报告 MUST 标注「题库覆盖不足」与实际覆盖题数。

#### Scenario: 会话内不重题

- **WHEN** 一场面试已出过「Redis 缓存穿透」
- **THEN** 后续任何轮次（含换题）不再选取该题

#### Scenario: 小题库提前收尾

- **WHEN** 题库仅 5 题而主问题上限为 12，面试出完 5 题后策略返回 `None`
- **THEN** 引擎输出收尾提问并结束会话，报告标注实际覆盖题数与「题库覆盖不足」

### Requirement: 结构化评估（rubric）

每一轮回答 MUST 由 LLM 按固定 rubric 产出结构化评估。评分维度由 `config/rubric.yaml` 配置驱动，默认四维：准确性（correctness）、深度（depth）、表达（communication）、真实性（authenticity，判断是否在编造）；新增维度只改配置，引擎与报告 MUST NOT 硬编码维度名。每维度 1-5 分，输出 MUST 为可解析 JSON：`{scores: {...}, decision: "follow_up"|"next_question"|"finish", reason: str, follow_up_question: str?}`。当 `decision = follow_up` 时 `follow_up_question` MUST 非空；为空或非法时引擎 MUST 按 `next_question` 兜底并记录原因。解析失败时系统 MUST 重试至多 2 次，仍失败则该轮标记为 `evaluation_failed` 并按保守决策（换题）继续，面试不中断。

#### Scenario: 一轮完整评估

- **WHEN** 候选人对「Redis 缓存穿透」一题作出包含布隆过滤器与空值缓存两种方案的答
- **THEN** 评估 JSON 的 `depth` 得分高于仅答「加缓存」的基线回答，且 `decision` 反映回答质量

#### Scenario: 评估输出不可解析

- **WHEN** LLM 连续 3 次返回非 JSON 文本
- **THEN** 该轮记 `evaluation_failed`，引擎按「换题」继续，面试流程不中断，失败轮在报告中单独标注

#### Scenario: 追问决策缺追问文本

- **WHEN** 评估返回 `decision = follow_up` 但 `follow_up_question` 为空
- **THEN** 引擎按换题继续并记录兜底原因，面试不中断

### Requirement: 追问决策规则

引擎 MUST 将追问决策权交给评估结果，同时 MUST 内置两条硬规则作为兜底：同一父题下追问不得超过 3 层（防止无限深挖）；会话主问题数达到配置上限（`PRESSME_MAX_QUESTIONS`，默认 12）时 MUST 收尾。**追问轮不计入主问题数**，但作为 Turn 完整记录。兜底规则 MUST 优先于 LLM 决策执行。

#### Scenario: 触及追问层数上限

- **WHEN** 某父题已连续追问 3 层且评估仍建议 `follow_up`
- **THEN** 引擎忽略该建议，执行换题，并在轮次记录中标注「触发追问上限」

#### Scenario: 达到主问题数上限

- **WHEN** 会话已出满 12 道主问题（追问轮不计入）
- **THEN** 引擎输出收尾提问并将会话置为 `finished`

### Requirement: 面试类型可扩展

引擎核心循环 MUST 与具体面试类型解耦：类型（当前实现 `technical`，预留 `behavioral` 等）只决定 prompt 模板与选题信号，不改变状态机与评估管线。新增面试类型 MUST 通过注册新类型与对应模板实现，核心引擎代码零修改。

#### Scenario: 注册行为面类型

- **WHEN** 后续新增 `behavioral` 面试类型
- **THEN** 新增内容为一个类型定义 + prompt 模板文件，`session.py` / `grader.py` 等核心文件不变

### Requirement: 流式交互

面试问答 MUST 通过 SSE（Server-Sent Events）流式输出：面试官的提问与评估反馈边生成边推送，前端实时渲染。SSE 事件 MUST 定义三种类型：`question`（提问）、`feedback`（评估反馈）、`done`（轮次结束含结构化 verdict）。`question` 事件用于开场首题与中断恢复重发；后续新题与追问由 `done` 事件携带（含该轮 verdict 与下一动作）。

#### Scenario: 一轮问答的流式序列

- **WHEN** 候选人提交一轮回答
- **THEN** 前端依次收到 `feedback` 流（评估文字逐段到达）与 `done` 事件（含该轮 verdict 与下一题或追问）

### Requirement: LLM 依赖隔离

引擎 MUST NOT 直接依赖任何具体 LLM SDK：所有模型调用经 llm-provider 规格定义的抽象接口完成。测试 MUST 能以录放 mock 替代真实 provider，使面试引擎的单测不发出任何网络请求。

#### Scenario: 离线单测

- **WHEN** 执行 `pytest`
- **THEN** 全部面试引擎用例在录放 mock 下通过，无任何真实 API 调用，CI 无需凭证