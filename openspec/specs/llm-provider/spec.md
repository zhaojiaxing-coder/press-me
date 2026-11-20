# llm-provider Specification

## Purpose

把所有模型调用收敛到单一抽象接口之后，使引擎不绑定任何具体 LLM 供应商，测试可用录放 mock 完全离线运行，且未来切换或新增供应商的成本为一个文件。本规格定义抽象契约、内置实现与配置方式。向量嵌入模型的抽象独立为 embedding-provider 规格。

## Requirements

### Requirement: 统一抽象接口

系统 MUST 定义 `LLMProvider` 协议，至少包含：`chat(messages, *, json_mode=False, temperature=0.7) -> ChatResponse` 与 `stream_chat(messages) -> Iterator[str]` 两个方法。`ChatResponse` 为值对象：`content: str`（响应文本）+ `raw: dict`（供应商原始响应，供日志与录放）。引擎、评估、报告生成等所有消费方 MUST 仅依赖此协议，禁止 import 任何具体供应商 SDK。

#### Scenario: 消费方只面向协议编程

- **WHEN** 检查 `engine/` 与 `report/` 下的全部源码
- **THEN** 无任何文件引用具体供应商 SDK，模型调用全部经由协议接口

### Requirement: 内置实现

系统 MUST 内置两个实现：`DashScopeProvider`（阿里云百炼，默认，复用作者 aether-ai 项目验证过的接入方式）与 `OllamaProvider`（本地模型，零成本离线备选）。provider MUST 通过环境变量 `PRESSME_LLM_PROVIDER` 选择，缺省 `dashscope`。

#### Scenario: 切换到本地模型

- **WHEN** 设置 `PRESSME_LLM_PROVIDER=ollama` 并配置本地 Ollama 地址
- **THEN** 全部模型调用走本地服务，无需任何云端 API Key

#### Scenario: 新增供应商

- **WHEN** 后续需要接入另一家模型供应商
- **THEN** 新增一个实现文件并在 provider 注册表登记即可，引擎与测试零修改

### Requirement: 录放 mock

测试 MUST 提供 `MockProvider`：按「消息内容 hash → 预录响应」查表返回，未命中时以可配置的默认响应兜底。mock MUST 支持录制模式（真实调用落盘）与回放模式（离线回放），使 CI 全绿不依赖网络与密钥。

#### Scenario: CI 离线全绿

- **WHEN** 在无任何 API Key 的环境执行 `pytest`
- **THEN** 全部用例通过 mock 查表或默认响应运行，无网络请求发出

### Requirement: 失败语义统一

所有 provider 实现 MUST 将超时、限流、认证失败映射为统一的 `LLMError` 异常层级，携带 `retryable: bool` 标记。引擎 MUST 仅对 `retryable=True` 的错误自动重试（至多 2 次），其余错误直接上抛为轮次失败。

#### Scenario: 限流自动重试

- **WHEN** provider 返回限流错误
- **THEN** 引擎自动重试至多 2 次；仍失败则该轮标记失败，面试不中断
