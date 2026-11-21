# resume-profile Specification

## Purpose

把候选人的 PDF 简历解析为结构化画像（技能、项目、经历），使面试引擎的出题与追问能锚定在候选人真实做过的事情上，而非通用题库随机抽题。本规格定义解析契约、画像结构与降级行为。

**状态**：PDF 本地解析、画像持久化、`/api/profiles` 查询与 PATCH 人工校正、画像页 JSON 字段级校验已实现；「画像驱动选题信号」待 interview-engine 消费时接入。

## Domain Model

Profile 记录 MUST 包含：

| 字段 | 类型 | 约束 |
|---|---|---|
| id | 整数主键 | 自增 |
| raw_text | 文本 | 简历全文提取文本，非空 |
| skills | 文本列表 | 解析出的技能关键词，如 `["Java","Redis","Kafka"]` |
| projects | JSON 列表 | 每项含 `name` / `description` / `tech_stack` / `highlights` |
| education | JSON | 学校、专业、学历、毕业时间 |
| source_path | 文本 | 简历文件来源路径（仅本地记录，不进仓库） |
| manually_edited | 布尔 | 人工校正后置 true，默认 false |
| created_at | 时间戳 | 自动维护 |

## Requirements

### Requirement: PDF 简历解析

画像导入 SHALL 经 `POST /api/profiles {path: <简历.pdf>}` 触发，从 PDF 提取全文文本，并从中解析出技能列表与项目列表。解析 MUST 在本地完成，不得将简历内容发送至任何远端服务（隐私红线）。

#### Scenario: 导入一份中文技术简历

- **WHEN** 对一份包含「技能清单 + 两个项目经历」的中文 PDF 简历执行导入
- **THEN** 库中新增一条 Profile，`skills` 非空、`projects` 数量与简历中的项目小节一致，且响应返回解析结果（`ProfileView`）供人工核对

#### Scenario: PDF 为扫描图片

- **WHEN** 简历 PDF 无可提取文本层（纯扫描件）
- **THEN** 系统返回 422「无法提取文本」，不写库，提示用户提供文本版简历

### Requirement: 人工校正入口

自动解析 SHALL 允许人工校正：前端画像页提供 JSON 原地校正（经 `PATCH /api/profiles/{id}` 提交），`GET /api/profiles/current` 读取当前画像。当前画像 = 最新创建的 Profile；会话启动可显式指定 `profile_id`。校正后的画像 MUST 覆盖自动解析结果并标记 `manually_edited = true`；编辑为原地覆盖，历史面试报告因持有生成时画像快照而不受影响（见 report 规格）。

#### Scenario: 修正解析错误的项目名

- **WHEN** 自动解析把项目名识别错误，用户执行编辑并修正
- **THEN** 后续面试使用修正后的项目名出题，且画像记录标记为人工校正过

### Requirement: 画像驱动选题信号

画像 SHALL 向面试引擎提供两类选题信号：**技能信号**（skills 用于匹配题库）与**项目信号**（projects 用于生成项目深挖题）。技能信号匹配 SHALL 支持双路：topic/tags 精确匹配（技能词与专题名一致时优先）与语义匹配（技能文本经 `EmbeddingProvider` 嵌入后在题库向量召回，契约见 embedding-provider 规格，如「JVM 调优」召回「GC 算法」类题目）。信号产出的候选题 MUST 已过滤排除标记（见 question-bank 规格「题目排除标记」）。引擎消费信号时的具体策略由 interview-engine 规格定义，本规格只保证信号可用且结构化。

#### Scenario: 画像含 Kafka 技能且题库含 Kafka 专题

- **WHEN** 面试引擎请求技能信号
- **THEN** 信号中 Kafka 精确匹配题库 `topic=Kafka` 与 `tags` 含 `Kafka` 的题目

#### Scenario: 技能与专题名不一致时的语义召回

- **WHEN** 画像技能为「JVM 调优」而题库无同名专题
- **THEN** 语义匹配通道召回 GC/内存结构相关题目进入候选池，面试不因标签对不上而漏掉考点

### Requirement: 画像缺失时的降级

当库中无任何 Profile 时，面试引擎 SHALL 以「通用题库模式」运行：仅基于题库出题，不生成项目深挖题，并在面试开始时明确告知候选人当前模式。系统 MUST NOT 因缺少画像而拒绝启动面试。

#### Scenario: 无画像启动面试

- **WHEN** 未导入简历直接启动面试
- **THEN** 面试正常进行，仅出题库题，会话元数据记录 `profile_id = null`

## HTTP 接口

| 方法 | 路径 | 请求体 | 响应 |
|---|---|---|---|
| POST | `/api/profiles` | `{path: str}` | `ProfileView`（解析结果，供人工核对） |
| GET | `/api/profiles/current` | — | `ProfileView` 或 204（无画像） |
| GET | `/api/profiles/{id}` | — | `ProfileView` |
| PATCH | `/api/profiles/{id}` | `{skills?, projects?, education?}` | `ProfileView`（`manually_edited = true`） |

```
ProfileView = {id, skills[], projects[{name, description, tech_stack[], highlights[]}],
               education{school, major, degree, graduation}, manually_edited, created_at}
```

`raw_text` MUST NOT 出现在任何 HTTP 响应中——简历原文只留本地库。PDF 无文本层时返回 422，正文提示「无法提取文本，请提供文本版简历」。
