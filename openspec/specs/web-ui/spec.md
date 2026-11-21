# web-ui Specification

## Purpose

把面试会话、报告、题库与画像暴露为可在浏览器操作的单一工作台。前端是独立 TypeScript 工程，构建产物由 FastAPI 静态挂载；本规格定义视图契约、流式渲染、错误降级与「不复制后端口径」的边界。

**状态**：已实现工作台外壳与 5 个视图（面试 / 会话 / 报告 / 题库 / 画像），构建产物由 FastAPI 挂载；业务接口未实现时按 501 降级，不伪造数据。原静态骨架页已删除，不保留第二套界面。画像导入、结构化展示与 JSON 原地校正已接通并带字段级校验；剩余缺口见 `docs/todo.md`。

## 技术选型

Vue 3（Composition API + `<script setup lang="ts">`）+ Vite + TypeScript（`strict`）+ Pinia + Vue Router + ECharts（按需注册 `radar` / `line` / `bar`）。**不引入 UI 组件库**（聊天气泡、维度卡、逐轮表均为自定义布局，组件库的体积与样式覆盖成本大于收益）。选型理由与被否方案见 `docs/architecture.md` §3「前端」行。

## Domain Model

前端只持有视图状态，不持有业务真值；所有聚合口径（均分、总分、强弱项阈值）由 API 返回。

| 状态 | 字段 | 来源 |
|---|---|---|
| `SessionView` | `id` / `state` / `interview_type` / `strategy` / `profile_id` / `turns[]` / `current_question?` | `GET /api/sessions/{id}` |
| `TurnView` | `turn_index` / `question_text` / `answer_text` / `parent_turn_id` / `scores` / `decision` / `evaluation_failed` | 同上，`done` 后拉全量会话状态补齐（前端不自行拼接状态） |
| `StreamBuffer` | 当前轮 `feedback` 文本，按 chunk 追加 | SSE `feedback` 事件 |
| `ReportView` | `total` / `weights` / `profile_snapshot` / `dimensions[]` / `topics[]` / `turns[]` / `comments` / `suggestions[]` / `missing_turns[]` / `coverage` / `tokens` | `GET /api/sessions/{id}/report` |
| `BankStats` | `total` / `embedded` / `excluded` / `by_topic[]` | `GET /api/bank/stats` |
| `ProfileView` | `skills[]` / `projects[]` / `manually_edited` | `GET /api/profiles/current` |

## API 依赖（归属能力规格定义，本规格只依赖响应形态）

| 资源 | 端点 | 归属 | 状态 |
|---|---|---|---|
| 运行期口径（分制 / 权重 / 字数与主问题上限） | `GET /api/meta` | interview-engine | 契约已定义，端点已实现 |
| 会话启动 / 恢复 / 结束 / 列表 | `POST /api/sessions`、`GET /api/sessions/{id}`、`POST /api/sessions/{id}/finish`、`GET /api/sessions` | interview-engine | 契约已定义（该规格「HTTP 接口」节）；仅 `POST /sessions` 占位 501，其余未注册 |
| 回答提交（SSE） | `POST /api/sessions/{id}/answer` | interview-engine | 契约已定义；端点占位 501 |
| 报告 | `GET /api/sessions/{id}/report`、`GET /api/reports`、`POST /api/sessions/{id}/report/regen` | report | 契约已定义；仅 `GET /sessions/{id}/report` 占位 501，其余未注册 |
| 题库导入 / 排除 / 统计 / 检索 | `POST /api/bank/import`、`PATCH /api/questions/{id}`、`GET /api/bank/stats`、`POST /api/bank/exclude`、`GET /api/questions`、`GET /api/search` | question-bank | 契约已定义（该规格「HTTP 接口」节）；file 通道与统计 / 排除 / 题目浏览 / 检索已实现，url / feishu 通道 501 |
| 画像导入 / 校正 | `POST /api/profiles`、`PATCH /api/profiles/{id}`、`GET /api/profiles/current` | resume-profile | 已注册：本地 PDF 解析、当前画像、原地 PATCH（`manually_edited`） |

> 口径原则：HTTP 契约由各归属能力规格定义（CLI 只承担文件系统批量导入，与 file 通道语义等价），本规格只依赖响应形态，不复述业务规则；新增端点时改归属规格，不改本表以外的内容。
>
> 降级现状：未注册端点返回 JSON 404（已实现，smoke 有回归用例）；501 仅来自 3 个占位端点（会话创建 / 回答提交 / 报告）与未实现的导入通道（url / feishu）。前端对 501 之外的「能力不可用」响应同样按「错误边界与安全」行内降级，不伪造数据。

## Requirements

### Requirement: 构建与交付契约

前端源码 MUST 位于仓库根 `frontend/`，`npm run build` MUST 产出到 `src/pressme/web/dist/`（`index.html` + `assets/`），由 FastAPI 挂载于 `/`；挂载目录 MUST 可由 `PRESSME_WEB_DIR` 覆盖（默认 `src/pressme/web/dist`）。路由注册顺序 MUST 保证 `/api/*` 先于静态挂载匹配，静态资源 MUST NOT 遮蔽任何 API 路径。

构建产物 MUST NOT 进入 git（`.gitignore` 排除 `frontend/node_modules/`、`frontend/dist/` 与 `src/pressme/web/dist/`）。挂载目录不存在时，服务 MUST 在 `/` 返回内置构建提示页（含 `make web` 命令与 Node 版本要求），MUST NOT 返回 404——保证「未构建也能起服务」，因此 `make setup` MUST NOT 依赖 Node。

前端使用 history 路由，页面深链（如 `/report/3`）MUST 回落到 `index.html` 并返回 200；缺失的静态资源（`/assets/*` 或带扩展名的路径）MUST 保持 404，MUST NOT 回落为 HTML。未注册的 `/api/*` 路径 MUST 返回 JSON 404，MUST NOT 回落为 SPA HTML——回落判据 MUST 排除 `api/` 前缀。

#### Scenario: 未构建前端时启动

- **WHEN** 全新克隆后仅执行 `make setup && make serve`（未安装 Node、未构建前端）
- **THEN** `GET /` 返回 200 与构建提示页，`GET /api/health` 返回 200，两者互不影响

#### Scenario: 构建后静态资源与 API 共存

- **WHEN** 执行 `make web` 后访问 `/` 与 `/api/health`
- **THEN** `/` 返回 SPA 入口，`/api/health` 仍返回 JSON，无路径遮蔽

#### Scenario: 构建后未注册的 API 路径

- **WHEN** 前端已构建，请求一个未注册的 API 路径（如 `GET /api/typo`）
- **THEN** 返回 JSON 404，不返回 index.html

### Requirement: 流式回答契约（SSE over POST）

`POST /api/sessions/{id}/answer` 的流 MUST 用 `fetch` + `ReadableStream` 消费——`EventSource` 只支持 GET，无法承载 POST，MUST NOT 使用 `EventSource`。

客户端 MUST 按 `event:` 字段分发 `question` / `feedback` / `done` / `error` 四类事件（契约见 interview-engine 规格「流式交互」）。分帧 MUST 按空行边界切分并保留跨 chunk 残余缓冲——单次 `read()` 可能截断半个事件或一个事件包含多帧。

`error` 事件 MUST 以行内提示呈现（含 `retryable` 语义：可重试给出「重试」按钮，不可重试提示原因），MUST NOT 清空当前会话已经渲染的内容。

收到 `done` MUST 解锁输入框并渲染 `next.action`；下一题 MUST 被渲染且 MUST NOT 因 `done` 先到而丢失。客户端 MAY 在 `done` 后统一拉全量会话状态渲染下一题（现有实现即此路径，口径只由后端决定）；若增量消费 `question` 事件，MUST 渲染为下一题气泡。`evaluation_failed = true` 的 `done` MUST 显示「评估缺失」标记。流异常结束且未收到 `done` 时，MUST 显示可点击的「重连」，重连走 `GET /api/sessions/{id}` 拉取全量状态，MUST NOT 丢弃已渲染轮次、MUST NOT 重复提交上一次回答。

#### Scenario: 事件被 chunk 边界截断

- **WHEN** 一次 `read()` 返回的半段数据以 `data: {"content":"布` 结尾，下一次 `read()` 补齐剩余部分
- **THEN** 客户端拼出完整 JSON 并正确渲染，不抛解析异常、不丢字

#### Scenario: 流中断后重连

- **WHEN** `feedback` 流式过程中网络中断，未收到 `done`
- **THEN** 输入框保持锁定并出现「重连」；点击后拉取会话全量状态，已渲染轮次仍在，会话从当前轮继续

#### Scenario: done 与 question 的先后

- **WHEN** 一轮回答提交成功，引擎决定换题
- **THEN** 同一 answer 流先发出 `done`（verdict + `next.action`），后发出 `question`（下一题文本），服务端顺序 MUST NOT 颠倒；增量消费事件的客户端遇顺序颠倒视为协议违规，记录告警并按「拉全量状态」兜底（`done` 后统一拉全量的客户端不受顺序影响）

### Requirement: 回答输入约束

发送按钮 MUST 在以下条件同时成立时才可用：去首尾空白后非空、无进行中的请求、会话状态为 `questioning`。

中文输入法组合态下按 Enter MUST NOT 触发发送（`compositionstart` 至 `compositionend` 之间），否则中文回答会被截断误发；Shift+Enter MUST 插入换行；Enter MUST 发送。

单条回答超过 `MAX_ANSWER_CHARS`（取后端 `PRESSME_MAX_ANSWER_CHARS` 配置，默认 8000，前后端 MUST 同值）时，前端 MUST 在输入层拦截并显示剩余字数，MUST NOT 静默截断后提交。

#### Scenario: 输入法选字时回车

- **WHEN** 用户用拼音输入法输入「缓存穿透」的过程中按 Enter 确认候选词
- **THEN** 该 Enter 仅用于上屏，不发送回答；输入框内容保留

#### Scenario: 空回答

- **WHEN** 输入框为空或仅含空格
- **THEN** 发送按钮为禁用态，无法发起请求

### Requirement: 会话视图

会话页 MUST 渲染：面试官与候选人气泡（区分角色）、当前题的追问层级（子回合缩进并标注「追问」）、每轮的维度分数与决策、`evaluation_failed` 轮的显式标记（不得静默隐藏）。

流式追加时 MUST 自动滚动到底部；用户主动上滚后 MUST 暂停自动滚动并显示「回到最新」，点击后恢复。

#### Scenario: 追问层级呈现

- **WHEN** 第 5 轮是对第 4 轮的追问
- **THEN** 第 5 轮以缩进气泡呈现并标注「追问」，主问题序号不递增

#### Scenario: 失败轮可见

- **WHEN** 某轮 `evaluation_failed = true`
- **THEN** 该轮显示「评估缺失」标记，且不显示维度分数（不显示 0 分或满分）

### Requirement: 报告视图

报告页 MUST 包含：总分与各维度均分、维度雷达图、按专题的强弱项表、逐轮摘要（题 / 得分 / 决策）、综合评语、改进建议、数据缺失小节。

页面 MUST 显式标注「均分不含评估失败轮」，MUST 展示题库覆盖不足时的实际覆盖题数。雷达图的分制上限 MUST 取自 rubric 配置（经 `GET /api/meta` 返回），MUST NOT 硬编码。前端 MUST NOT 重算均分、总分或强弱项判定，一律渲染 API 返回值——口径只允许存在于后端一处。

#### Scenario: 含失败轮的报告

- **WHEN** 会话含 1 轮 `evaluation_failed`
- **THEN** 报告页在「数据缺失」小节列出该轮，雷达图与均分不含该轮，页面脚注说明排除规则

### Requirement: 题库与画像视图

题库页 MUST 支持：三通道导入（本地文件 / URL / 飞书文件夹）并展示逐条导入结果（新增 N / 跳过 M / 失败原因）、题目的排除开关（可逆，带按 `source` 的批量入口）、按专题的统计。

画像页 MUST 支持：PDF 导入、技能与项目的结构化展示、JSON 原地校正（提交前做 schema 校验并定位到出错字段）、`manually_edited` 标记展示。无画像时 MUST 显示「通用题库模式」提示。

#### Scenario: 导入部分失败

- **WHEN** 一次导入 21 条中 2 条解析失败
- **THEN** 页面展示「新增 19 / 跳过 0 / 失败 2」并可展开失败原因，成功条目已入库

### Requirement: 错误边界与安全

后端 4xx/5xx、以及流异常 MUST 以非阻塞方式呈现（toast 或行内提示），MUST 保留已渲染内容，MUST NOT 清空会话历史或整页跳错误页。

浏览器侧 MUST NOT 存放任何模型供应商密钥，MUST NOT 直连供应商域名，所有模型调用只能经后端 API。

#### Scenario: 后端返回 501

- **WHEN** 未实现的接口返回 501
- **THEN** 页面显示「该能力待实现」的行内提示，其余区域可正常浏览

### Requirement: 键盘可达与动效降级

所有交互元素 MUST 可达（Tab 顺序、可见焦点环）、对比度 ≥ 4.5:1。系统偏好 `prefers-reduced-motion: reduce` 时，流式打字动画 MUST 关闭，文本 MUST 直接呈现。

#### Scenario: 关闭动效偏好

- **WHEN** 用户系统开启「减少动态效果」
- **THEN** `feedback` 文本整段出现，无逐字动画
