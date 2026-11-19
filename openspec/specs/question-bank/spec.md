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
| content_hash | 文本 | 非空；`title+body` 的 SHA-256，用于增量导入去重 |
| embedding | 向量(1024) | 可空；pgvector 存储，由 `pressme embed` 或导入后自动生成；为空的题仅参与 BM25 通道 |
| embedded_at | 时间戳 | 可空；嵌入完成时间，用于断点续嵌与增量判定 |
| created_at / updated_at | 时间戳 | 自动维护 |

## Requirements

### Requirement: 统一题目 schema 与存储

系统 SHALL 使用单一 PostgreSQL 库存储全部导入的题目（本地开发由 Docker Compose 提供，连接串可配置）。所有导入通道 MUST 产出同一 schema 的记录，禁止各通道私有存储格式。

#### Scenario: 首次导入后题目可检索

- **WHEN** 任一导入通道成功导入至少一道题
- **THEN** 该题以统一 schema 落入 PostgreSQL 库，且可被检索接口按关键词与语义双通道召回

#### Scenario: schema 不存在时自动初始化

- **WHEN** 任何命令在目标库的 schema 不存在时启动
- **THEN** 系统自动建表（含 pgvector 扩展与向量列）后继续，不要求用户手动执行建库步骤

### Requirement: 本地文件导入

`pressme import file <路径>` SHALL 支持导入 `.md` 与 `.xml` 两种格式的题库文件（对应作者现有的 md/xml 双格式语料）。导入器 MUST 按文件内既有结构切分题目：md 按「标题层级 + 问题句式」识别题边界，xml 按既有题库标签切分。单个文件导入失败 SHALL 中断并报告，不写半成品数据。

#### Scenario: 导入 md 题库

- **WHEN** 对一份含 21 题的 `JVM面试必会.md` 执行导入
- **THEN** 库中新增 21 条记录，`source` 为 `local:<文件名>`，`topic` 取自文件声明的专题名

#### Scenario: 重复导入同一文件

- **WHEN** 对已导入过的文件再次执行导入
- **THEN** 系统按 `content_hash` 跳过已存在题目，只导入新增题，并在输出中报告「跳过 N 条 / 新增 M 条」

### Requirement: 飞书文档同步

`pressme sync feishu --folder <token>` SHALL 增量拉取指定飞书文件夹下的在线文档并转为题目。同步 MUST 以文档的 `update_time` 为增量游标：仅重新解析自上次同步后更新过的文档，未变化的文档 MUST NOT 重复消耗 API 配额。同步器 SHALL 记录每个文档的 token 与上次同步时间到本地 `sync_state` 表。

#### Scenario: 首次全量同步

- **WHEN** 对一个含 21 篇 docx 的文件夹执行首次同步
- **THEN** 系统逐篇拉取正文、切分题目入库，`source` 记为 `feishu:<doc_token>`，输出每篇的题目数与耗时

#### Scenario: 增量同步

- **WHEN** 在首次同步成功后再次执行同步，且期间仅 1 篇文档被编辑
- **THEN** 系统只重新拉取并解析那 1 篇，其余 20 篇按增量游标跳过

#### Scenario: 飞书凭证缺失

- **WHEN** 未配置飞书应用凭证时执行同步
- **THEN** 系统以非零码退出并提示需要哪些环境变量，不产生部分导入

### Requirement: 外部 URL 导入

`pressme import url <地址>` SHALL 一次性抓取外部八股文页面，解析题目后入库。该导入 MUST 是离线一次性行为：导入完成后系统不保留对该 URL 的定时访问。抓取 MUST 尊重目标站点的 `robots.txt` 与基本礼貌延迟（同域请求间隔 ≥ 2 秒）。

#### Scenario: 导入一个题库网页

- **WHEN** 对一个公开的八股文页面 URL 执行导入
- **THEN** 页面中的题目被解析入库，`source` 记为 `url:<域名>`；若页面结构无法解析出题目，系统报告失败原因且不写库

### Requirement: 混合检索接口

系统 SHALL 提供 BM25 与向量双通道检索，并以 RRF（Reciprocal Rank Fusion）融合结果：输入查询词与可选 topic 过滤，返回按融合分排序的题目列表（默认 top 20）。

- BM25 通道 MUST 在题目标题、正文、答案、标签四字段上建索引；
- 向量通道 MUST 对 `title + body + answer` 拼接文本的嵌入做 pgvector 余弦相似度检索；
- 两通道 MUST 各取 top 50 候选后按 `score(d) = Σ 1/(k + rank_i(d))`（k=60）融合；
- 当查询词命中多个同题不同源记录时，系统 SHALL 按 `content_hash` 去重后返回。

#### Scenario: 关键词检索（术语精确）

- **WHEN** 以查询词「索引 下推」且 `topic=MySQL` 检索
- **THEN** 返回 MySQL 专题中包含这两个词的题目，BM25 通道主导排序

#### Scenario: 语义检索（关键词不重叠）

- **WHEN** 以查询词「JVM 调优经验」检索，题库中相关题为「GC 算法」「内存结构」（标题与正文不含「调优」一词）
- **THEN** 向量通道召回这些语义相关题并进入融合结果，即使 BM25 通道零命中

#### Scenario: 嵌入缺失或服务不可用时的降级

- **WHEN** 题目尚未嵌入（`embedding` 为空）或嵌入服务当前不可用
- **THEN** 检索自动退化为纯 BM25 通道，结果可用且不报错，降级 MUST 在日志中留痕

#### Scenario: 空库检索

- **WHEN** 库中无任何题目时执行检索
- **THEN** 返回空列表，不报错

### Requirement: 题目嵌入

系统 SHALL 提供 `pressme embed` 命令对语料生成向量嵌入：默认仅处理 `embedding` 为空的题目（增量嵌入），`--all` 强制全量重嵌。三个导入通道成功入库新题后，MUST 自动对新题触发嵌入（自动嵌入可通过配置关闭，退化为仅手动命令）。

嵌入 MUST 通过 `EmbeddingProvider` 协议完成（默认 DashScope `text-embedding-v3`，1024 维，与 pgvector 列宽一致）。单条嵌入失败 MUST NOT 阻塞整批：记录失败原因，该题退化为仅 BM25 可召回。

#### Scenario: 增量嵌入

- **WHEN** 库中 100 题已嵌入、20 题未嵌入时执行 `pressme embed`
- **THEN** 仅对 20 题调用嵌入 API，输出「跳过 100 / 新增嵌入 20 / 失败 N」

#### Scenario: 导入后自动嵌入

- **WHEN** 导入一份含 10 道新题的 md 文件且自动嵌入开启
- **THEN** 10 题入库后立即完成嵌入，向量通道可召回它们

#### Scenario: 嵌入 API 失败

- **WHEN** 嵌入过程中 API 返回错误（配额耗尽或网络故障）
- **THEN** 已成功的嵌入保留，失败题目标记为未嵌入并输出失败原因；命令以非零码退出，但题目数据不丢失、不损坏

### Requirement: 语料与代码分离

仓库 SHALL 只包含代码与 `data/samples/` 下的示例题目；真实语料库文件与导入原文 MUST 被 `.gitignore` 排除。系统 MUST 提供 `scripts/seed_samples.py` 将示例题写入库，保证新环境 `make setup` 后可立即体验完整流程。

#### Scenario: 克隆仓库后零配置启动

- **WHEN** 用户克隆仓库、安装依赖、执行 `make setup`
- **THEN** 库中至少有 20 条示例题，无需任何外部凭证即可跑通一次面试
