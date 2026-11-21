# question-bank Specification

## Purpose

把分散在三处（本地文件、飞书文档、外部网页）的技术面试题统一为结构化语料，提供确定性的检索能力，供面试引擎出题与追问使用。本规格定义语料的存储形态、三条导入通道的行为契约与检索接口。

## Domain Model

一条 Question 记录 MUST 包含以下字段：

| 字段 | 类型 | 约束 |
|---|---|---|
| id | 整数主键 | 自增 |
| title | 文本 | 非空；题的简短标题 |
| body | 文本 | 非空；题干正文 |
| answer | 文本 | 可空；参考答案（外部题库可能缺失） |
| topic | 文本 | 非空；专题名，如「Redis」「JVM」「RAG」 |
| difficulty | 枚举 | `easy` / `medium` / `hard`，缺省 `medium` |
| source | 文本 | 非空；来源标识，如 `local:agent-interview`、`feishu:<doc_token>`、`url:<域名>` |
| tags | 文本列表 | 可空；细分标签，如 `["索引","事务"]` |
| content_hash | 文本 | 非空；`SHA-256(UTF-8(title + "\n" + body))`，用于增量导入去重。所有导入通道与 seed 脚本 MUST 使用同一拼接规范，否则跨通道去重失效。唯一约束为 `(content_hash, source)`——同一道题来自 md 与飞书时各存一条，检索按 `content_hash` 去重；若只对 `content_hash` 建唯一索引，「多源同题去重」这条检索需求将永不触发 |
| excluded | 布尔 | 缺省 `false`；为 `true` 的题 MUST NOT 参与检索与选题（如 HR/行为面语料），标记可逆、不删数据 |
| excluded_by_sync | 布尔 | 缺省 `false`；标记该题的 `excluded` 由同步器因「源文档从快照消失」写入。文档回归时只撤销此标记，人工排除 MUST NOT 被顺手改回 |
| embedding | `vector(1024)` | 可空；pgvector 原生列，配 HNSW 索引（`vector_cosine_ops`）；维度契约见 embedding-provider 规格；由嵌入触发入口（HTTP）或导入后自动生成；为空的题仅参与 BM25 通道 |
| embedded_at | 时间戳 | 可空；嵌入完成时间，用于断点续嵌与增量判定 |
| created_at / updated_at | 时间戳 | 自动维护 |

## Requirements

### Requirement: 统一题目 schema 与存储

系统 SHALL 使用单一 PostgreSQL 库存储全部导入的题目（本地开发由 Docker Compose 提供，连接串可配置）。所有导入通道 MUST 产出同一 schema 的记录，禁止各通道私有存储格式。

**现状**：存储已是 **PostgreSQL 16 + pgvector 单栈**，`embedding` 为原生 `vector(1024)` 并建有 HNSW（`vector_cosine_ops`）索引。**嵌入与两个触发入口均已实现**：`bank.embed_pending`（增量/全量，分批提交、单条失败不阻塞整批）、`POST /api/bank/embed`（202 + `GET /api/bank/jobs/{id}` 轮询）、导入后自动嵌入（受 `PRESSME_AUTO_EMBED` 控制）。`bank.search` 在调用方不给 `query_vector` 时用当前 `EmbeddingProvider` 现场嵌入查询词；库中无向量或嵌入失败才降级为纯 BM25 并在 `notes` 留痕。

#### Scenario: 首次导入后题目可检索

- **WHEN** 任一导入通道成功导入至少一道题
- **THEN** 该题以统一 schema 落入 PostgreSQL 库，且可被检索接口按关键词与语义双通道召回

#### Scenario: schema 不存在时自动初始化

- **WHEN** 任何命令在目标库的 schema 不存在时启动
- **THEN** 系统自动建表（含 pgvector 扩展与向量列）后继续，不要求用户手动执行建库步骤

### Requirement: 本地文件导入

`pressme import <路径>` SHALL 支持导入单个文件或整个目录（目录递归，仅取 `.md` / `.xml`），对应作者现有的 md/xml 双格式语料。CLI 只承担文件系统批量入口，其余能力一律经 HTTP。导入器 MUST 按文件内既有结构切分题目：md 以标题层级为题边界（二级及以下标题各为一题，不做问题句式过滤；混入的非问题标题用排除标记剔除），xml 按既有题库标签切分。专题名声明约定：YAML front matter 的 `topic` 字段优先，其次文件首个一级标题，均无时取文件名（去扩展名）。失败分两层：**文件级失败**（文件不可读、格式非法、切分不出任何题目）SHALL 中断该文件导入并报告，不写任何数据；**条目级失败**（文件可解析但个别题目切分/校验失败）不中断整批，已成功条目保持入库，失败条目逐条报告原因（见「HTTP 接口」的 `failed[]`）。

#### Scenario: 导入 md 题库

- **WHEN** 对一份含 21 题的 `JVM面试必会.md` 执行导入
- **THEN** 库中新增 21 条记录，`source` 为 `local:<文件名>`，`topic` 取自文件声明的专题名

#### Scenario: 重复导入同一文件

- **WHEN** 对已导入过的文件再次执行导入
- **THEN** 系统按 `content_hash` 跳过已存在题目，只导入新增题，并在输出中报告「跳过 N 条 / 新增 M 条」

#### Scenario: 文件内个别题目解析失败

- **WHEN** 一份含 21 题的 md 文件中有 2 题切分失败，其余 19 题合法
- **THEN** 19 题入库，2 条失败原因逐条报告，不因条目级失败回滚整批

### Requirement: 飞书文档同步

飞书同步 SHALL 经 `POST /api/bank/import {channel: "feishu", target: <文件夹 token>}` 触发，增量拉取指定飞书文件夹下的在线文档并转为题目：同步端点返回 `202 {job_id, total}`，进度经 `GET /api/bank/jobs/{job_id}` 轮询（`kind = import_feishu`）。同步 MUST 以文档的 `update_time` 为增量游标：仅重新解析自上次同步后更新过的文档，未变化的文档 MUST NOT 重复消耗 API 配额。同步器 SHALL 记录每个文档的 token 与上次同步时间（UTC）到本地 `sync_state` 表。

**删除与题号重排**：同步 MUST NOT 直接删除题目。本次快照中某文档缺失时，MUST 将该 `source` 下全部题目置 `excluded = true`，并在 `sync_state` 记 `missing_at`；文档重新出现时 MUST 撤销该标记。题目身份判据是 `content_hash`（标题 + 正文），与文档内题号无关——题号重排既不产生新题，也不丢旧题；正文改动才会被当作新题，旧题由上述缺失规则归档。

#### Scenario: 首次全量同步

- **WHEN** 对一个含 21 篇 docx 的文件夹执行首次同步
- **THEN** 系统逐篇拉取正文、切分题目入库，`source` 记为 `feishu:<doc_token>`，输出每篇的题目数与耗时

#### Scenario: 增量同步

- **WHEN** 在首次同步成功后再次执行同步，且期间仅 1 篇文档被编辑
- **THEN** 系统只重新拉取并解析那 1 篇，其余 20 篇按增量游标跳过

#### Scenario: 文档被删除

- **WHEN** 某篇已同步的文档在飞书侧被删除后再次执行同步
- **THEN** 该 `source` 下题目全部置 `excluded = true`，数据保留；文档恢复后重新同步会撤销该标记

#### Scenario: 飞书凭证缺失

- **WHEN** 未配置飞书应用凭证时执行同步
- **THEN** 系统返回错误并提示需要哪些环境变量，不产生部分导入

### Requirement: 外部 URL 导入

URL 导入 SHALL 经 `POST /api/bank/import {channel: "url", target: <地址>}` 触发，一次性抓取外部八股文页面，解析题目后入库。该导入 MUST 是离线一次性行为：导入完成后系统不保留对该 URL 的定时访问。抓取 MUST 尊重目标站点的 `robots.txt` 与基本礼貌延迟（同域请求间隔 ≥ 2 秒），并 MUST 设置请求超时（默认 15 秒），超时按导入失败处理并报告原因。

#### Scenario: 导入一个题库网页

- **WHEN** 对一个公开的八股文页面 URL 执行导入
- **THEN** 页面中的题目被解析入库，`source` 记为 `url:<域名>`；若页面结构无法解析出题目，系统报告失败原因且不写库

### Requirement: 题目排除标记

系统 SHALL 支持把已入库题目标记为排除（`excluded = true`）：单条经 `PATCH /api/questions/{id}`（界面为开关），批量经 `POST /api/bank/exclude`（`source` 覆盖整篇文档，`ids` 指定集合；`excluded` 缺省 `true`，传 `false` 即批量恢复）。排除标记用于「同步全量语料但部分内容不参与出题」的场景（如飞书文件夹中的 HR/行为面文档，见 project.md 范围边界）。检索接口与出题策略 MUST 过滤 `excluded = true` 的题目；排除 MUST 可逆，不删除数据。

#### Scenario: 排除整篇 HR 面文档

- **WHEN** 飞书同步拉取了含 HR 面问题的文档，用户以 `source = feishu:<doc_token>` 批量排除
- **THEN** 后续检索与面试选题不再召回这些题，题库数据本身保留

#### Scenario: 恢复被排除的题

- **WHEN** 对已排除的题执行 include
- **THEN** 该题重新参与检索与选题

#### Scenario: 批量恢复整篇文档

- **WHEN** 对按 `source` 批量排除过的文档以 `excluded = false` 批量恢复
- **THEN** 该来源下全部题目重新参与检索与选题

### Requirement: 混合检索接口

系统 SHALL 提供 BM25 与向量双通道检索，并以 RRF（Reciprocal Rank Fusion）融合结果：输入查询词与可选 topic 过滤，返回按融合分排序的题目列表（默认 top 20）。

- BM25 通道 MUST 在题目标题、正文、答案、标签四字段上建索引；切词方案 MUST 确定且索引与查询一致：中文按字符 bigram（单字退化为 unigram），ASCII 连续字母/数字及 `_+#` 按词切分（保留 C++/C# 等整词；零外部依赖，不引入分词库）；
- 向量通道 MUST 对 `title + body + answer` 拼接文本的嵌入做 pgvector 余弦相似度检索；
- 两通道 MUST 各取 top 50 候选后按 `score(d) = Σ 1/(k + rank_i(d))`（k=60）融合；
- 两通道 MUST 过滤 `excluded = true` 的题目；
- 当查询词命中多个同题不同源记录时，系统 SHALL 按 `content_hash` 去重后返回。

#### Scenario: 关键词检索（术语精确）

- **WHEN** 以查询词「索引 下推」且 `topic=MySQL` 检索
- **THEN** 返回 MySQL 专题中包含这两个词的题目，BM25 通道主导排序

#### Scenario: 语义检索（关键词不重叠）

- **WHEN** 以查询词「JVM 调优经验」检索，题库中相关题为「GC 算法」「内存结构」（标题与正文不含「调优」一词）
- **THEN** 向量通道召回这些语义相关题并进入融合结果，即使 BM25 通道零命中

#### Scenario: 嵌入缺失或服务不可用时的降级

- **WHEN** 题目尚未嵌入（`embedding` 为空）或嵌入服务当前不可用
- **THEN** 检索自动退化为纯 BM25 通道，结果可用且不报错；降级 MUST 双留痕——服务端 WARNING 日志（供事后排查）与响应 `notes[]`（供调用方即时判断）。两者缺一视为未实现

#### Scenario: 空库检索

- **WHEN** 库中无任何题目时执行检索
- **THEN** 返回空列表，不报错

### Requirement: 题目嵌入

系统 SHALL 提供嵌入触发入口（经 HTTP，由题库页发起）：默认仅处理 `embedding` 为空的题目（增量嵌入），全量重嵌需显式勾选。触发为异步任务并回传进度，形状见「HTTP 接口」：`POST /api/bank/embed {all?}` → `202 {job_id, total}`，进度经 `GET /api/bank/jobs/{job_id}` 轮询。配置性错误（维度不符、未知 provider）MUST 在 202 之前报 400；运行期失败（无 Key、鉴权、限流、网络）MUST 落进该任务的终态：全部条目失败时 `state=failed` 且 `message` 带首条原因，不得报 `done`。三个导入通道成功入库新题后，MUST 自动对新题触发嵌入（自动嵌入可通过配置关闭，退化为仅手动触发）。

嵌入 MUST 通过 embedding-provider 规格定义的 `EmbeddingProvider` 协议完成。向量维度 MUST 与 pgvector 列宽一致（默认 DashScope `text-embedding-v3`，1024 维）；不一致时 MUST 报错并提示处理路径，禁止静默截断或填充。单条嵌入失败 MUST NOT 阻塞整批：记录失败原因，该题退化为仅 BM25 可召回。

#### Scenario: 增量嵌入

- **WHEN** 库中 100 题已嵌入、20 题未嵌入时经嵌入入口触发增量嵌入
- **THEN** 仅对 20 题调用嵌入 API，输出「跳过 100 / 新增嵌入 20 / 失败 N」

#### Scenario: 导入后自动嵌入

- **WHEN** 导入一份含 10 道新题的 md 文件且自动嵌入开启
- **THEN** 10 题入库后立即完成嵌入，向量通道可召回它们

#### Scenario: 嵌入 API 失败

- **WHEN** 嵌入过程中 API 返回错误（配额耗尽或网络故障）
- **THEN** 已成功的嵌入保留，失败题目标记为未嵌入并输出失败原因；任务报告失败条数与原因，但题目数据不丢失、不损坏

### Requirement: 语料与代码分离

仓库 SHALL 只包含代码与 `data/samples/` 下的示例题目；真实语料库文件与导入原文 MUST 被 `.gitignore` 排除。系统 MUST 提供 `scripts/seed_samples.py` 将示例题写入库，保证新环境 `make setup` 后可立即体验完整流程。

#### Scenario: 克隆仓库后零配置启动

- **WHEN** 用户克隆仓库、安装依赖、执行 `make setup`
- **THEN** 库中至少有 20 条示例题，无需任何外部凭证即可跑通一次面试

## HTTP 接口

CLI 只保留文件系统批量导入：`pressme import <文件|目录>` ≡ `POST /api/bank/import {channel: "file", target}`；其余能力只提供 HTTP，不再并行维护 CLI。

| 方法 | 路径 | 请求体 | 响应 |
|---|---|---|---|
| POST | `/api/bank/import` | `{channel: "file"\|"url"\|"feishu", target: str, auto_embed?: bool}` | `ImportResult` |
| GET | `/api/bank/stats` | — | `{total, embedded, excluded, by_topic[{topic, count}]}` |
| GET | `/api/questions` | query: `topic?`, `q?`, `limit=20` | `QuestionView[]`（`q` 为题面子串过滤，匹配 title/body，非混合检索入口；混合检索供引擎内部选题使用） |
| PATCH | `/api/questions/{id}` | `{excluded: bool}` | `QuestionView` |
| POST | `/api/bank/exclude` | `{source?: str, ids?: int[], excluded?: bool}` | `{affected: int}`（`excluded` 缺省 `true`，`false` 为批量恢复；`source` 与 `ids` 同时给出时取交集；两者都不给 → 400） |
| GET | `/api/search` | query: `q`（必填）、`topic?`、`limit=20` | `SearchResult`（见下） |
| POST | `/api/bank/embed` | `{all?: bool}` | `202 {job_id, total}`（异步） |
| GET | `/api/bank/jobs/{job_id}` | — | `JobStatus`（嵌入与飞书同步共用） |

```
ImportResult  = {channel, added, skipped, failed[{target, reason}], auto_embed}
QuestionView  = {id, title, body, answer?, topic, difficulty, source,
                 tags[], excluded, embedded}
SearchResult  = {query, degraded, notes[], hits[{question: QuestionView,
                 score, channels[], sources[]}]}
JobStatus     = {job_id, kind: "embed"|"import_feishu",
                 state: "running"|"done"|"failed",
                 processed, total, added?, skipped?, failed[{target, reason}], message?}
```

`SearchResult.degraded = true` 表示向量通道缺席（题目未嵌入或服务不可用），此时 `channels` 只含 `bm25`；`sources` 为同一 `content_hash` 合并后的来源列表。

`ImportResult.auto_embed` 取值 `done` / `partial` / `skipped` / `not_requested`：`done` = 新题全部嵌入成功；`partial` = 部分成功（失败条目同时出现在 `failed[]`）；`skipped` = 请求了但嵌入不可用（无 Key、维度不符、provider 不支持），此时 MUST 照常入库并如实标注，不得因此拒绝整批导入；`not_requested` = 未请求且配置关闭。

长任务（飞书同步、嵌入）MUST 以 `202 + job_id` 同步返回、经 `GET /api/bank/jobs/{job_id}` 轮询进度；单文件的 `file` 通道与单页 `url` 通道 MUST 同步返回 `ImportResult`，不得无谓地引入轮询。

部分失败 MUST 以 `failed[]` 逐条返回原因，已成功条目 MUST 保持入库（不因单条失败回滚整批）。
