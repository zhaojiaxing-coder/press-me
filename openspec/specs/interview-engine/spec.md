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

`abandoned` **不是**持久状态：会话停在 `questioning` 且长期无新轮次时，由读取侧标记 `stale`（见「会话静默与报告补偿」），避免为一个展示需求引入状态迁移与批量改写。

## Requirements

### Requirement: 会话状态机

系统 SHALL 以显式状态机驱动会话，状态迁移 MUST 可持久化（PostgreSQL `sessions` / `turns` 表）。任意时刻中断进程后重启，会话 MUST 能从数据库恢复到最后状态，不丢失已完成的轮次。恢复时若最后一轮已提问但尚未作答，MUST 在 `GET /api/sessions/{id}` 响应中返回该题（`current_question` 与未作答 Turn），不丢弃也不跳过。

#### Scenario: 中断恢复

- **WHEN** 一次面试进行到第 4 轮（已作答）时进程被杀掉，随后重新连接同一会话
- **THEN** 前 4 轮的提问、回答与评估完整存在，面试从第 5 轮继续

#### Scenario: 恢复未作答的当前题

- **WHEN** 会话最后一轮已提问但候选人尚未回答时进程中断，随后恢复
- **THEN** 响应中返回当前问题与未作答 Turn，候选人可继续作答；已提交回答的轮次不重发

#### Scenario: 非法状态迁移

- **WHEN** 对已 `finished` 的会话再次提交回答
- **THEN** 系统拒绝该提交并返回表达「会话已结束」的错误，不产生新轮次

### Requirement: 会话管理

系统 SHALL 提供会话的启动、恢复、主动结束与历史查询：

- 启动：`POST /api/sessions`（可选参数 `interview_type` / `strategy` / `profile_id`，缺省 `technical` / `skill_first` / 最新画像）；响应为 JSON `SessionView`（含首题 `current_question`），客户端直接渲染首题，不依赖流式事件；
- 恢复：`GET /api/sessions/{id}` 返回会话状态、全部已完成轮次与未作答的 `current_question`；
- 主动结束：`POST /api/sessions/{id}/finish`；结束后按 report 规格触发报告；
- 历史：`GET /api/sessions` 输出会话 id、时间、类型、状态与主问题数（`SessionSummary[]`）。

#### Scenario: 缺省参数启动

- **WHEN** 未指定任何参数启动面试且库中存在画像
- **THEN** 会话以 `technical` 类型、`skill_first` 策略、最新画像创建，首题随 `SessionView` 返回（`current_question` 非空）

#### Scenario: 主动结束

- **WHEN** 候选人在第 5 道主问题后主动结束
- **THEN** 会话置 `finished`，已完成轮次保留，报告按实际轮次生成

### Requirement: 会话静默与报告补偿

`questioning` 状态会话距最后一轮超过 `PRESSME_ABANDON_AFTER_HOURS`（默认 24）时，`GET /api/sessions` 的 `SessionSummary` MUST 置 `stale = true` 供界面显示「已搁置」；系统 MUST NOT 自动改写会话状态（避免把「明天继续」误判为放弃）。

`finished` 超过 `PRESSME_REPORT_RETRY_MINUTES`（默认 5）仍未进入 `reported` 时，`GET /api/sessions/{id}/report` MUST 幂等触发生成并返回 202；报告生成 MUST NOT 只依赖进程内后台任务——进程重启后仍须能补上。

#### Scenario: 隔夜未续的会话

- **WHEN** 会话最后一条轮次是 26 小时前，用户打开会话列表
- **THEN** 该会话显示「已搁置」（`stale = true`），状态仍为 `questioning`，点进去可继续作答

#### Scenario: 报告生成被进程重启打断

- **WHEN** 会话 `finished` 超过 5 分钟仍无报告
- **THEN** 请求报告接口返回 202 并触发生成，重复请求幂等，不会生成两份

### Requirement: 回答提交校验

提交的回答 MUST 为非空文本（去除首尾空白后长度 > 0）且长度不超过 `PRESSME_MAX_ANSWER_CHARS`（默认 8000）；空回答与超长回答 MUST 被拒绝（HTTP 400）且不产生轮次、不触发评估。该上限是后端校验，CLI 与 HTTP 同口径；web-ui 的输入层拦截（`MAX_ANSWER_CHARS`）MUST 与本配置同值。对非 `questioning` 状态会话的提交按状态机规则拒绝。

#### Scenario: 提交空回答

- **WHEN** 候选人提交空字符串或纯空白
- **THEN** 系统返回 400 与明确提示，会话状态与轮次不变

#### Scenario: 提交超长回答

- **WHEN** 经 CLI 或 HTTP 提交超过 `PRESSME_MAX_ANSWER_CHARS` 的回答
- **THEN** 系统返回 400 与明确提示，不产生轮次、不触发评估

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

每一轮回答 MUST 由 LLM 按固定 rubric 产出结构化评估。评分维度由 `config/rubric.yaml` 配置驱动，默认四维：准确性（correctness）、深度（depth）、表达（communication）、真实性（authenticity，判断是否在编造）；新增维度只改配置，引擎与报告 MUST NOT 硬编码维度名。该文件 MUST 至少提供三组键：`dimensions[{key, display, weight, prompt_hint}]`、`scoring{scale_min, scale_max, total, feedback_min_chars, feedback_max_chars}`、`thresholds{weak, strong, min_samples}`（契约与默认值见仓库根 `config/rubric.yaml`）。每维度分数 MUST 落在 rubric 配置的 `scale_min`–`scale_max` 区间（默认 1–5），输出 MUST 为可解析 JSON：`{scores: {...}, decision: "follow_up"|"next_question"|"finish", reason: str, feedback: str, follow_up_question: str?}`。`reason` 是给日志与报告的判定依据，`feedback` 是给候选人的当轮反馈正文（SSE `feedback` 事件的唯一来源），字数 SHOULD 落在 `feedback_min_chars`–`feedback_max_chars` 区间，违反时仅记录警告，MUST NOT 为此重试或截断。

每轮 MUST 只发起一次模型调用：评分、决策与反馈 MUST 由同一次调用产出——分数与反馈分头生成会出现「深度 2 分但反馈很温柔」的口径冲突。反馈是否升级为独立流式调用，须由 report 规格的校准集给出依据后再改。当 `decision = follow_up` 时 `follow_up_question` MUST 非空；为空或非法时引擎 MUST 按 `next_question` 兜底并记录原因。解析失败时系统 MUST 重试至多 2 次，仍失败则该轮标记为 `evaluation_failed` 并按保守决策（换题）继续，面试不中断。

#### Scenario: 一轮完整评估

- **WHEN** 候选人对「Redis 缓存穿透」一题作出包含布隆过滤器与空值缓存两种方案的答
- **THEN** 评估 JSON 的 `depth` 得分高于仅答「加缓存」的基线回答，且 `decision` 反映回答质量

#### Scenario: 评估输出不可解析

- **WHEN** LLM 连续 3 次返回非 JSON 文本
- **THEN** 该轮记 `evaluation_failed`，引擎按「换题」继续，面试流程不中断，失败轮在报告中单独标注

#### Scenario: 追问决策缺追问文本

- **WHEN** 评估返回 `decision = follow_up` 但 `follow_up_question` 为空
- **THEN** 引擎按换题继续并记录兜底原因，面试不中断

### Requirement: 上下文预算与费用可见

每轮请求的 messages MUST 按固定结构组装，顺序为：system（面试类型 persona）→ 画像/题库摘要 → 最近 K 轮原文（`PRESSME_MAX_CONTEXT_TURNS`，默认 6）→ 当前题与当前回答。引擎 MUST NOT 把全量历史无上限地塞入请求。

上下文 token 总量 MUST 受 `PRESSME_MAX_CONTEXT_TOKENS`（默认 8000）约束。超限时 MUST 按固定顺序降级：先丢弃最早的追问原文 → 仍超限则把更早轮次压缩为单行摘要 → 仍超限则保留 system、当前题与当前回答。摘要 MUST 为抽取式拼接（题干首句 + 该轮分数与决策），MUST NOT 调用模型生成——每轮仅一次模型调用是硬约束。若当前题与当前回答本身已超预算，本轮 MUST 硬失败：经 answer 流发 `error` 事件（`code = context_overflow`，`retryable = false`），提示候选人缩短回答后重新提交；该轮不评估、不产生 Turn、不计入主问题数。MUST NOT 截断当前题或当前回答。

每轮 input/output token MUST 记入 Turn（取供应商返回的 usage；缺失时按字符数估算并标记 `tokens_estimated = true`）。报告 MUST 汇总本场 token 总量，使费用可核对。

#### Scenario: 长会话触发裁剪

- **WHEN** 第 12 道主问题（含追问共 20 轮）时上下文估算为 9200 token，超过上限 8000
- **THEN** 引擎丢弃最早的追问原文后重算，仍超限则把更早轮次压成抽取式摘要，当前题与当前回答完整保留，请求成功发出

#### Scenario: 当前题与回答本身超预算

- **WHEN** 裁剪与摘要后，system + 当前题 + 当前回答仍超过 `PRESSME_MAX_CONTEXT_TOKENS`
- **THEN** 本轮不评估，answer 流返回 `error`（`code = context_overflow`，`retryable = false`），会话停在当前题等待缩短后的回答，不产生 Turn

#### Scenario: 用量可核对

- **WHEN** 一场 12 主问题的面试结束
- **THEN** 报告中可见本场 input/output token 合计与按轮分布，标记估算的轮次可辨识

### Requirement: 追问决策规则

引擎 MUST 将追问决策权交给评估结果，同时 MUST 内置两条硬规则作为兜底：同一父题下追问不得超过 `PRESSME_MAX_FOLLOWUP_DEPTH`（默认 3）层（防止无限深挖）；会话主问题数达到配置上限（`PRESSME_MAX_QUESTIONS`，默认 12）时 MUST 收尾。**追问轮不计入主问题数**，但作为 Turn 完整记录。兜底规则 MUST 优先于 LLM 决策执行。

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

面试问答 MUST 通过 SSE（Server-Sent Events）流式输出，**单条流承载全部事件**，事件 MUST 定义四种类型：`question`（下一题）、`feedback`（评估反馈）、`done`（轮次收束含结构化 verdict）、`error`（本轮处理异常中断，载荷 `{code, message, retryable}`）。

顺序 MUST 固定：一次 `POST /api/sessions/{id}/answer` 的响应内依次推送 `feedback` → `done` → `question`（会话收尾时无 `question`）。同一连接保证顺序，`question` MUST 在对应 `done` 之后发出，客户端 MUST NOT 在 `done` 之前渲染下一题。恢复会话不依赖事件重发：未作答的当前题随 `GET /api/sessions/{id}` 的 `current_question` 返回（见「会话管理」）。

事件 `id` MUST 为会话内单调递增值，仅用于日志与乱序排查；answer 流是一次性请求-响应流，MUST NOT 要求跨请求补发，中断后按 web-ui 规格拉全量状态恢复。

`done` 表示该轮已收束——包括 `evaluation_failed` 的保守收束（此时 `verdict` 为 null、`evaluation_failed = true`，`next` 仍携带换题动作）；`error` 表示该轮处理异常中断、未产出决策（含 `context_overflow`）。`error` MUST NOT 替代 `done`，`done` 也 MUST NOT 掩盖异常中断。

`feedback` 正文 MUST 取自该轮 verdict 的 `feedback` 字段，由同一次模型调用产出；MUST NOT 为生成反馈再次调用模型。「逐段到达」的流式效果 MUST 由服务端在调用完成后把 feedback 正文分段推送实现，MUST NOT 表述或实现为第二次流式模型调用。

#### Scenario: 一轮问答的流式序列

- **WHEN** 候选人提交一轮回答
- **THEN** 同一 answer 流依次返回 `feedback`（verdict.feedback 分段推送）、`done`（verdict + `next.action`）、`question`（下一题文本），顺序不得颠倒

#### Scenario: 评估失败轮的收束

- **WHEN** 某轮 LLM 输出连续 3 次不可解析，标记 `evaluation_failed`
- **THEN** answer 流仍返回 `done`（`verdict = null`、`evaluation_failed = true`、`next.action = next_question`），不发 `error`，面试继续

### Requirement: LLM 依赖隔离

引擎 MUST NOT 直接依赖任何具体 LLM SDK：所有模型调用经 llm-provider 规格定义的抽象接口完成。测试 MUST 能以录放 mock 替代真实 provider，使面试引擎的单测不发出任何网络请求。

#### Scenario: 离线单测

- **WHEN** 执行 `pytest`
- **THEN** 全部面试引擎用例在录放 mock 下通过，无任何真实 API 调用，CI 无需凭证
## HTTP 接口

HTTP 是会话能力的唯一入口；CLI 只承担文件系统批量导入（见 question-bank「HTTP 接口」），不提供会话命令。

| 方法 | 路径 | 请求体 | 响应 |
|---|---|---|---|
| POST | `/api/sessions` | `{interview_type?, strategy?, profile_id?}` | `SessionView`（含首题） |
| GET | `/api/sessions` | — | `SessionSummary[]` |
| GET | `/api/sessions/{id}` | — | `SessionView`（turns 全量） |
| POST | `/api/sessions/{id}/answer` | `{answer: str}` | `text/event-stream`（feedback / done / question / error） |
| POST | `/api/sessions/{id}/finish` | — | `{state: "finished"}` |
| GET | `/api/meta` | — | `MetaView`（分制 / 权重 / 阈值 / 各类上限） |

```
SessionView    = {id, state, interview_type, strategy, profile_id, turns[], current_question?}
SessionSummary = {id, state, interview_type, created_at, main_question_count}
TurnView       = {turn_index, question_text, answer_text?, parent_turn_id?,
                  scores?, decision?, feedback?, evaluation_failed, tokens_in?, tokens_out?}
```

SSE 事件载荷：

```
DonePayload     = {turn_index, verdict?, evaluation_failed, next{action}}
                  verdict = {scores{key: score}, decision, reason, feedback}
                  evaluation_failed = true 时 verdict 为 null
QuestionPayload = {turn_index, question_text, parent_turn_id?}
MetaView        = {max_answer_chars, max_questions, max_followup_depth, max_context_tokens,
                   rubric{version, scale_min, scale_max, weak, strong, min_samples,
                          dimensions[{key, display, weight}]}}
FeedbackPayload = {content}        # 增量片段，拼接后等于 verdict.feedback
ErrorPayload    = {code, message, retryable}
```

错误语义：空回答或超过 `PRESSME_MAX_ANSWER_CHARS` → 400；非 `questioning` 状态提交 → 409；会话不存在 → 404；上下文超预算 → SSE `error{code:"context_overflow"}`。
