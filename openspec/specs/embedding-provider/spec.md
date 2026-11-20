# embedding-provider Specification

## Purpose

把向量嵌入调用收敛到单一抽象接口之后，使导入、检索与画像信号不绑定任何具体嵌入供应商，测试可用确定性 mock 完全离线运行。本规格定义抽象契约、内置实现、维度一致性与失败语义。语料侧的嵌入时机与降级行为见 question-bank 规格。

## Requirements

### Requirement: 统一抽象接口

系统 MUST 定义 `EmbeddingProvider` 协议，至少包含：`name: str`、`dimension: int`（该供应商产出向量的维度）与 `embed(texts: list[str]) -> list[list[float]]`（批量嵌入，返回顺序与输入一致）。导入自动嵌入、`pressme embed`、向量检索通道与画像语义信号 MUST 仅依赖此协议，禁止 import 任何具体供应商 SDK。

#### Scenario: 消费方只面向协议编程

- **WHEN** 检查 `ingest/`、`retrieve/` 与画像信号相关源码
- **THEN** 无任何文件引用具体嵌入供应商 SDK，调用全部经由协议接口

#### Scenario: 批量嵌入顺序一致

- **WHEN** 以 3 段文本调用 `embed`
- **THEN** 返回 3 个向量且与输入顺序一一对应

### Requirement: 内置实现与选择

系统 MUST 内置两个实现：`DashScopeEmbeddingProvider`（默认，`text-embedding-v3`，1024 维）与 `OllamaEmbeddingProvider`（本地模型，零成本离线备选，模型可配置）。provider MUST 通过环境变量 `PRESSME_EMBEDDING_PROVIDER` 选择，缺省 `dashscope`；导入后自动嵌入由 `PRESSME_AUTO_EMBED` 控制，缺省开启。

#### Scenario: 切换到本地嵌入

- **WHEN** 设置 `PRESSME_EMBEDDING_PROVIDER=ollama` 并配置本地 Ollama 地址与嵌入模型
- **THEN** 全部嵌入调用走本地服务，无需任何云端 API Key

#### Scenario: 新增供应商

- **WHEN** 后续需要接入另一家嵌入供应商
- **THEN** 新增一个实现文件并在注册表登记即可，检索与引擎零修改

### Requirement: 维度一致性

pgvector 列宽 MUST 与默认供应商声明的维度一致（当前 1024）。嵌入结果维度与列宽不一致时，系统 MUST 报错并提示处理路径（更换同维度模型，或迁移列宽后 `pressme embed --all` 全量重嵌），MUST NOT 静默截断、填充或写入失败向量。

#### Scenario: 换用不同维度的本地模型

- **WHEN** 切换到输出 768 维的 Ollama 嵌入模型且未迁移列宽
- **THEN** 嵌入命令报错并提示维度不匹配与两条处理路径，库中已有向量不被破坏

### Requirement: 失败语义统一

所有实现 MUST 将超时、限流、认证失败映射为统一的 `EmbeddingError` 异常层级，携带 `retryable: bool` 标记。批量嵌入中单条失败 MUST NOT 阻塞整批：记录失败原因，该题退化为仅 BM25 可召回（行为契约见 question-bank 规格）。

#### Scenario: 限流自动重试

- **WHEN** 嵌入 API 返回限流错误
- **THEN** 对 `retryable=True` 的错误自动重试至多 2 次；仍失败则记录原因并继续处理其余题目

### Requirement: 离线 mock

测试 MUST 提供 `MockEmbeddingProvider`：由文本 hash 派生确定性固定向量（同文本同向量、维度可配），使检索排序、RRF 融合与降级用例在无网络无密钥下可复现。

#### Scenario: CI 离线全绿

- **WHEN** 在无任何 API Key 的环境执行 `pytest`
- **THEN** 全部嵌入相关用例经 mock 运行，无网络请求发出