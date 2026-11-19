# interview-engine Specification

## Purpose

定义面试会话的核心循环：从画像与题库出发出题，接收候选人回答，按 rubric 结构化评估，基于评估结论决策下一步动作（追问 / 换题 / 结束），最终收敛为一次完整面试。本规格是 press-me 的核心，状态机、评估与决策必须确定可测。

## Session Lifecycle

```
created → questioning ⇄ (follow_up | next_question) → finished → reported
```

- `created`：会话建立，已选定 Profile（可为 null）与初始选题策略
- `questioning`：已提问，等待候选人回答
- `follow_up`：基于当前题的追问（不计为新题，关联父题）
- `finished`：达到结束条件（轮数上限 / 候选人主动结束 / 引擎判定覆盖足够）
- `reported`：已生成面试报告

## Requirements

### Requirement: 会话状态机

系统 SHALL 以显式状态机驱动会话，状态迁移 MUST 可持久化（PostgreSQL `sessions` / `turns` 表）。任意时刻中断进程后重启，会话 MUST 能从数据库恢复到最后状态，不丢失已完成的轮次。

#### Scenario: 中断恢复

- **WHEN** 一次面试进行到第 4 轮时进程被杀掉，随后重新连接同一会话
- **THEN** 前 4 轮的提问、回答与评估完整存在，面试从第 5 轮继续

#### Scenario: 非法状态迁移

- **WHEN** 对已 `finished` 的会话再次提交回答
- **THEN** 系统拒绝该提交并返回表达「会话已结束」的错误，不产生新轮次

### Requirement: 出题策略可插拔

出题 MUST 通过策略接口完成，接口至少暴露两个方法：`next_question(context) -> Question`（新题）与 `follow_up(context, verdict) -> str`（追问）。系统 MUST 内置默认策略 `SkillFirstStrategy`（先项目深挖、后技能八股、按画像匹配度排序），并 MUST NOT 在任何引擎核心代码中硬编码具体选题规则。

#### Scenario: 新增一套策略不改引擎

- **WHEN** 后续新增一个「压力面策略」（连续追问直到候选人答错）
- **THEN** 实现方式为新增一个策略类并在配置中注册，引擎核心文件零修改

#### Scenario: 画像模式选题

- **WHEN** Profile 含项目「校园跑腿派单系统」且题库含对应专题题
- **THEN** 默认策略的前两轮 MUST 优先从该项目相关题目中出题

#### Scenario: 通用模式选题

- **WHEN** Profile 为 null
- **THEN** 默认策略从题库中按画像缺失时的话题分布抽题，不出项目深挖题

### Requirement: 结构化评估（rubric）

每一轮回答 MUST 由 LLM 按固定 rubric 产出结构化评估，维度至少包含：准确性（correctness）、深度（depth）、表达（communication）、真实性（authenticity，判断是否在编造）。每维度 1-5 分，输出 MUST 为可解析 JSON：`{scores: {...}, decision: "follow_up"|"next_question"|"finish", reason: str, follow_up_question: str?}`。解析失败时系统 MUST 重试至多 2 次，仍失败则该轮标记为 `evaluation_failed` 并按保守决策（换题）继续，面试不中断。

#### Scenario: 一轮完整评估

- **WHEN** 候选人对「Redis 缓存穿透」一题作出包含布隆过滤器与空值缓存两种方案的答
- **THEN** 评估 JSON 的 `depth` 得分高于仅答「加缓存」的基线回答，且 `decision` 反映回答质量

#### Scenario: 评估输出不可解析

- **WHEN** LLM 连续 3 次返回非 JSON 文本
- **THEN** 该轮记 `evaluation_failed`，引擎按「换题」继续，面试流程不中断，失败轮在报告中单独标注

### Requirement: 追问决策规则

引擎 MUST 将追问决策权交给评估结果，同时 MUST 内置两条硬规则作为兜底：同一父题下追问不得超过 3 层（防止无限深挖）；会话总轮数达到配置上限（默认 12 轮）时 MUST 收尾。兜底规则 MUST 优先于 LLM 决策执行。

#### Scenario: 触及追问层数上限

- **WHEN** 某父题已连续追问 3 层且评估仍建议 `follow_up`
- **THEN** 引擎忽略该建议，执行换题，并在轮次记录中标注「触发追问上限」

#### Scenario: 达到会话轮数上限

- **WHEN** 会话进行到第 12 轮
- **THEN** 引擎输出收尾提问并将会话置为 `finished`

### Requirement: 面试类型可扩展

引擎核心循环 MUST 与具体面试类型解耦：类型（当前实现 `technical`，预留 `behavioral` 等）只决定 prompt 模板与选题信号，不改变状态机与评估管线。新增面试类型 MUST 通过注册新类型与对应模板实现，核心引擎代码零修改。

#### Scenario: 注册行为面类型

- **WHEN** 后续新增 `behavioral` 面试类型
- **THEN** 新增内容为一个类型定义 + prompt 模板文件，`session.py` / `grader.py` 等核心文件不变

### Requirement: 流式交互

面试问答 MUST 通过 SSE（Server-Sent Events）流式输出：面试官的提问与评估反馈边生成边推送，前端实时渲染。SSE 事件 MUST 定义三种类型：`question`（提问）、`feedback`（评估反馈）、`done`（轮次结束含结构化 verdict）。

#### Scenario: 一轮问答的流式序列

- **WHEN** 候选人提交一轮回答
- **THEN** 前端依次收到 `feedback` 流（评估文字逐段到达）与 `done` 事件（含该轮 verdict 与下一题或追问）

### Requirement: LLM 依赖隔离

引擎 MUST NOT 直接依赖任何具体 LLM SDK：所有模型调用经 llm-provider 规格定义的抽象接口完成。测试 MUST 能以录放 mock 替代真实 provider，使面试引擎的单测不发出任何网络请求。

#### Scenario: 离线单测

- **WHEN** 执行 `pytest`
- **THEN** 全部面试引擎用例在录放 mock 下通过，无任何真实 API 调用，CI 无需凭证
