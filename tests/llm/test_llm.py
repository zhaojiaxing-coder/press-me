"""LLM 抽象：协议、供应商实现、录放 mock 与重试口径。

全部离线：`httpx.MockTransport` 冒充供应商接口，不触网、不需要 Key。
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from pressme import llm
from pressme.core.config import settings
from pressme.llm import dashscope, ollama
from pressme.llm.base import LLMAuthError, LLMError, LLMRateLimitError
from pressme.llm.mock import MockProvider, as_json, message_key

Handler = Callable[[httpx.Request], httpx.Response]


def _client(handler: Handler) -> Callable[[], httpx.Client]:
    transport = httpx.MockTransport(handler)
    return lambda: httpx.Client(transport=transport)


def _dashscope(handler: Handler, *, key: str = "sk-test") -> dashscope.DashScopeProvider:
    provider = dashscope.DashScopeProvider(client_factory=_client(handler))
    provider.api_key = key
    return provider


def _ollama(handler: Handler) -> ollama.OllamaProvider:
    provider = ollama.OllamaProvider(client_factory=_client(handler))
    provider.base_url = "http://ollama.test"
    return provider


# ---------- 注册表 ----------


def test_get_provider_reuses_instance_and_reports_unknown() -> None:
    first = llm.get_provider("mock")
    assert llm.get_provider("mock") is first  # 同进程复用，避免每次重建连接池

    with pytest.raises(LLMError, match="未知 LLM 供应商"):
        llm.get_provider("no-such-vendor")


def test_three_builtin_providers_are_registered() -> None:
    assert {"dashscope", "ollama", "mock"} <= set(llm.PROVIDERS)


# ---------- DashScope ----------


def test_dashscope_sends_json_mode_and_parses_content() -> None:
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            {
                "url": str(request.url),
                "auth": request.headers.get("authorization"),
                "body": json.loads(request.content),
            }
        )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"score": 4}'}}],
                "usage": {"total_tokens": 9},
            },
        )

    response = _dashscope(handler).chat(
        [{"role": "user", "content": "打分"}], json_mode=True, temperature=0.0
    )

    assert response.content == '{"score": 4}'
    assert response.raw["usage"]["total_tokens"] == 9
    assert seen[0]["url"] == dashscope.ENDPOINT
    assert seen[0]["auth"] == "Bearer sk-test"
    assert seen[0]["body"]["response_format"] == {"type": "json_object"}
    assert seen[0]["body"]["temperature"] == 0.0


def test_dashscope_maps_rate_limit_auth_and_server_errors() -> None:
    cases = [
        (429, LLMRateLimitError, True),
        (401, LLMAuthError, False),
        (500, LLMError, True),
    ]
    for status, expected, retryable in cases:
        provider = _dashscope(lambda request, s=status: httpx.Response(s, text="err"))
        with pytest.raises(expected) as caught:
            provider.chat([{"role": "user", "content": "hi"}])
        assert caught.value.retryable is retryable


def test_dashscope_without_key_fails_before_network() -> None:
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover - 不该被调用
        raise AssertionError("无 Key 时不得发请求")

    provider = _dashscope(handler, key="")
    with pytest.raises(LLMAuthError, match="PRESSME_DASHSCOPE_API_KEY"):
        provider.chat([{"role": "user", "content": "hi"}])


def test_dashscope_stream_parses_sse_deltas() -> None:
    body = (
        'data: {"choices":[{"delta":{"content":"你"}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"好"}}]}\n\n'
        "data: [DONE]\n\n"
    )
    provider = _dashscope(lambda request: httpx.Response(200, text=body))

    assert "".join(provider.stream_chat([{"role": "user", "content": "hi"}])) == "你好"


# ---------- Ollama ----------


def test_ollama_uses_format_json_and_parses_message() -> None:
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append({"url": str(request.url), "body": json.loads(request.content)})
        return httpx.Response(200, json={"message": {"content": '{"decision":"follow_up"}'}})

    provider = _ollama(handler)
    response = provider.chat([{"role": "user", "content": "决定"}], json_mode=True)

    assert response.content == '{"decision":"follow_up"}'
    assert seen[0]["url"] == "http://ollama.test/api/chat"
    assert seen[0]["body"]["format"] == "json"
    assert seen[0]["body"]["options"]["temperature"] == 0.7


def test_ollama_missing_model_points_to_pull_command() -> None:
    provider = _ollama(lambda request: httpx.Response(404, text="model not found"))

    with pytest.raises(LLMError, match="ollama pull"):
        provider.chat([{"role": "user", "content": "hi"}])


def test_ollama_stream_parses_ndjson_until_done() -> None:
    body = (
        '{"message":{"content":"你"},"done":false}\n'
        '{"message":{"content":"好"},"done":true}\n'
        '{"message":{"content":"不该被读"},"done":true}\n'
    )
    provider = _ollama(lambda request: httpx.Response(200, text=body))

    assert "".join(provider.stream_chat([{"role": "user", "content": "hi"}])) == "你好"


# ---------- 录放 mock ----------


def test_mock_replays_by_message_hash_and_falls_back() -> None:
    messages = [{"role": "user", "content": "什么是索引下推"}]
    key = message_key(messages, json_mode=False)
    provider = MockProvider({key: "索引下推是把过滤下推到存储引擎"})

    assert provider.chat(messages).content == "索引下推是把过滤下推到存储引擎"
    assert provider.chat([{"role": "user", "content": "别的问题"}]).content == '{"status": "ok"}'


def test_mock_key_separates_json_mode() -> None:
    messages = [{"role": "user", "content": "同一句话"}]

    assert message_key(messages, json_mode=True) != message_key(messages, json_mode=False)


def test_mock_records_inner_response_to_disk() -> None:
    # 不用 pytest 的 tmp_path：本机沙箱拦 mkdir 会让它的基目录 EEXIST
    with tempfile.TemporaryDirectory() as raw:
        target = Path(raw) / "rec.json"
        inner = MockProvider({}, default='{"score": 3}')
        recorder = MockProvider(record_to=target, inner=inner)
        messages = [{"role": "user", "content": "打分"}]

        assert recorder.chat(messages, json_mode=True).content == '{"score": 3}'
        assert json.loads(target.read_text(encoding="utf-8"))  # 已落盘

        replay = MockProvider.from_file(target)
        assert replay.chat(messages, json_mode=True).content == '{"score": 3}'


def test_mock_stream_yields_incrementally() -> None:
    messages = [{"role": "user", "content": "讲一下"}]
    provider = MockProvider({message_key(messages, json_mode=False): "abcdefghij"})

    pieces = list(provider.stream_chat(messages))

    assert len(pieces) > 1 and "".join(pieces) == "abcdefghij"


def test_as_json_rejects_non_object() -> None:
    assert as_json('{"a": 1}') == {"a": 1}
    with pytest.raises(LLMError, match="不是合法 JSON"):
        as_json("not json")
    with pytest.raises(LLMError, match="不是 JSON 对象"):
        as_json("[1, 2]")


# ---------- 重试口径 ----------


class _Flaky:
    name = "flaky"
    model = "v1"

    def __init__(self, failures: int, *, retryable: bool = True) -> None:
        self.calls = 0
        self._failures = failures
        self._retryable = retryable

    def chat(self, messages, *, json_mode=False, temperature=0.7):  # noqa: ANN001
        self.calls += 1
        if self.calls <= self._failures:
            raise LLMError("临时失败", retryable=self._retryable)
        from pressme.llm.base import ChatResponse

        return ChatResponse(content="ok")

    def stream_chat(self, messages):  # noqa: ANN001, pragma: no cover
        yield ""


def test_retry_only_for_retryable_errors_and_capped_at_two() -> None:
    recovered = _Flaky(failures=2)
    assert llm.chat_with_retry(recovered, [{"role": "user", "content": "x"}]).content == "ok"
    assert recovered.calls == 3  # 首次 + 2 次重试

    exhausted = _Flaky(failures=5)
    with pytest.raises(LLMError):
        llm.chat_with_retry(exhausted, [{"role": "user", "content": "x"}])
    assert exhausted.calls == 3

    fatal = _Flaky(failures=1, retryable=False)
    with pytest.raises(LLMError):
        llm.chat_with_retry(fatal, [{"role": "user", "content": "x"}])
    assert fatal.calls == 1  # 认证类错误不重试


def test_mock_is_selectable_by_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "mock")
    llm.reset_providers()

    assert llm.get_provider().name == "mock"