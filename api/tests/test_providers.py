"""What the Claude provider sends and how it fails, against a fake Anthropic client: no network, no credentials."""
import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from igneous import llm, providers
from igneous.providers import (
    ClaudeProvider,
    LLMDisabled,
    ProviderError,
    ProviderTimeout,
    ProviderUnavailable,
    accepts_effort,
)

SONNET = "us.anthropic.claude-sonnet-5-5"
HAIKU_4_5 = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
REQUEST = httpx2.Request("POST", "https://bedrock-runtime.us-east-1.amazonaws.com/model/x/invoke")


def _reply(text="{}", stop="end_turn", blocks=None):
    content = blocks if blocks is not None else [SimpleNamespace(type="text", text=text)]
    return SimpleNamespace(stop_reason=stop, content=content, usage=SimpleNamespace(input_tokens=5, output_tokens=7))


def _status(cls, code: int):
    return cls(f"status {code}", response=httpx2.Response(code, request=REQUEST), body=None)


class FakeMessages:
    def __init__(self, *outcomes):
        self.outcomes, self.sent = list(outcomes), []

    def create(self, **kwargs):
        self.sent.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@pytest.fixture
def bedrock(monkeypatch):
    """A provider whose client is a fake; `connect(*outcomes)` sets what each request gets back."""
    monkeypatch.setattr(providers.settings, "llm_enabled", True)
    provider = ClaudeProvider(SONNET, max_retries=2)

    def connect(*outcomes) -> FakeMessages:
        messages = FakeMessages(*outcomes)
        provider._instance = SimpleNamespace(messages=messages)
        return messages
    provider.connect = connect
    return provider


@pytest.mark.parametrize(("model", "takes_effort"), [
    (SONNET, True), ("us.anthropic.claude-opus-5-5", True), ("us.anthropic.claude-haiku-5-5", True),
    ("claude-opus-4-6", True), ("claude-sonnet-4-6", True), ("us.anthropic.claude-opus-4-5-20251101-v1:0", True),
    ("claude-fable-5-2", True),
    (HAIKU_4_5, False), ("anthropic.claude-sonnet-4-5-20250929-v1:0", False),
    ("anthropic.claude-opus-4-1-20250805-v1:0", False), ("anthropic.claude-sonnet-4-20250514-v1:0", False),
    ("anthropic.claude-3-5-haiku-20241022-v1:0", False), ("anthropic.claude-3-haiku-20240307-v1:0", False),
])
def test_effort_goes_to_the_models_that_take_it(model, takes_effort):
    assert accepts_effort(model) is takes_effort


def test_the_request_carries_system_schema_and_effort_by_model(bedrock):
    sent = bedrock.connect(_reply('{"a": 1}'), _reply('{"a": 2}'), _reply('{"a": 3}')).sent
    messages = [{"role": "system", "content": "S1"}, {"role": "system", "content": "S2"}, {"role": "user", "content": "U"}]
    result = bedrock.chat(messages, {"type": "object"}, max_tokens=99, effort="medium")
    assert result == providers.ChatResult('{"a": 1}', {"input_tokens": 5, "output_tokens": 7})
    assert sent[0] == {"model": SONNET, "max_tokens": 99, "messages": [{"role": "user", "content": "U"}],
                       "system": "S1\n\nS2",
                       "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": {"type": "object"}}}}
    bedrock.chat([{"role": "user", "content": "U"}], {"type": "object"}, model=HAIKU_4_5)
    assert sent[1]["output_config"] == {"format": {"type": "json_schema", "schema": {"type": "object"}}}
    bedrock.chat([{"role": "user", "content": "U"}], model="us.anthropic.claude-haiku-5-5", effort="low")
    assert sent[2]["output_config"] == {"effort": "low"} and "system" not in sent[2]


def test_the_sdk_is_the_only_retry_layer(bedrock, monkeypatch):
    sent = bedrock.connect(anthropic.APIConnectionError(request=REQUEST)).sent
    with pytest.raises(ProviderUnavailable, match="couldn't reach"):
        bedrock.chat([{"role": "user", "content": "U"}])
    assert len(sent) == 1  # the SDK already retried underneath; the provider adds no attempts
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "dummy-not-a-real-token")
    client = ClaudeProvider(SONNET, max_retries=3)._client()
    assert client.max_retries == 3


def test_a_caller_with_a_time_budget_bounds_each_call(bedrock):
    """A timeout bounds each attempt, retries replace IGNEOUS_HOSTED_RETRIES for that call only, and running out of
    time is ProviderTimeout, a kind of ProviderUnavailable."""
    messages = bedrock.connect(_reply("{}"), anthropic.APITimeoutError(request=REQUEST))
    client, copies = bedrock._instance, []
    bedrock._instance = SimpleNamespace(messages=messages, with_options=lambda **o: copies.append(o) or client)
    bedrock.chat([{"role": "user", "content": "U"}], timeout=90, retries=1)
    assert messages.sent[0]["timeout"] == 90 and copies == [{"max_retries": 1}]
    with pytest.raises(ProviderTimeout, match="didn't answer in time"):
        bedrock.tool_turn("S", [{"role": "user", "content": "q"}], [FIND], timeout=30, retries=0)
    assert messages.sent[1]["timeout"] == 30 and copies == [{"max_retries": 1}, {"max_retries": 0}]
    assert issubclass(ProviderTimeout, ProviderUnavailable)


@pytest.mark.parametrize(("outcome", "error", "words"), [
    (_reply(stop="refusal"), ProviderError, "declined"),
    (_reply("{", stop="max_tokens"), ProviderError, "cut off"),
    (_reply(blocks=[SimpleNamespace(type="thinking", thinking="")]), ProviderError, "no text"),
    (_status(anthropic.BadRequestError, 400), ProviderError, "rejected"),
    (_status(anthropic.RateLimitError, 429), ProviderUnavailable, "rate-limiting"),
    (_status(anthropic.AuthenticationError, 401), ProviderUnavailable, "refused"),
    (_status(anthropic.InternalServerError, 500), ProviderUnavailable, "failed"),
])
def test_failures_are_explicit_provider_errors(bedrock, outcome, error, words):
    bedrock.connect(outcome)
    with pytest.raises(error, match=words) as raised:
        bedrock.chat([{"role": "user", "content": "U"}])
    assert error is ProviderUnavailable or not isinstance(raised.value, ProviderUnavailable)


def test_no_token_or_the_kill_switch_is_llm_disabled(monkeypatch):
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(providers.settings, "llm_enabled", True)
    with pytest.raises(LLMDisabled, match="no model key"):
        ClaudeProvider(SONNET, 2).chat([{"role": "user", "content": "U"}])
    monkeypatch.setattr(providers.settings, "llm_enabled", False)
    with pytest.raises(LLMDisabled, match="IGNEOUS_LLM_ENABLED"):
        ClaudeProvider(SONNET, 2).chat([{"role": "user", "content": "U"}])
    assert issubclass(LLMDisabled, ProviderUnavailable) and issubclass(ProviderUnavailable, ProviderError)


def test_structured_parses_json_and_rejects_anything_else(monkeypatch):
    replies = iter(['{"topic": "providers"}', "not json", "[1, 2]"])
    calls = []

    def chat(messages, schema=None, **options):
        calls.append((messages, schema, options))
        return providers.ChatResult(next(replies), {"input_tokens": 3, "output_tokens": 2})

    monkeypatch.setattr(llm, "chat", chat)
    assert llm.structured("extract", "body", {"type": "object"}, model=HAIKU_4_5) == (
        {"topic": "providers"}, {"input_tokens": 3, "output_tokens": 2})
    assert calls[0] == ([{"role": "system", "content": "extract"}, {"role": "user", "content": "body"}],
                        {"type": "object"}, {"max_tokens": 4000, "effort": "low", "model": HAIKU_4_5})
    for _ in range(2):
        with pytest.raises(ProviderError, match="JSON"):
            llm.structured("extract", "body", {"type": "object"}, timeout=90, retries=1)
    assert calls[1][2] == {"max_tokens": 4000, "effort": "low", "model": None, "timeout": 90, "retries": 1}


def test_module_functions_reach_the_configured_models(monkeypatch):
    class Fake:
        def embed(self, texts, *, query=False):
            return [[float(len(text)), float(query)] for text in texts]

        def rerank(self, query, docs):
            return [float(len(doc)) for doc in docs]

        def chat(self, messages, schema=None, **options):
            return providers.ChatResult(json.dumps({"options": options}), {})

        def tool_turn(self, system, messages, tools, **options):
            return providers.TurnResult([{"type": "text", "text": system}], "end_turn", options)

    monkeypatch.setattr(providers, "_embedder", Fake)
    monkeypatch.setattr(providers, "_reranker", Fake)
    monkeypatch.setattr(providers, "_chat_model", Fake)
    assert providers.embed(["a", "abc"], query=True) == [[1.0, 1.0], [3.0, 1.0]]
    assert providers.rerank("q", ["short", "longer"]) == [5.0, 6.0]
    assert json.loads(providers.chat([{"role": "user", "content": "hi"}], max_tokens=12).text) == {
        "options": {"max_tokens": 12}}
    turn = providers.tool_turn("S", [{"role": "user", "content": "hi"}], [], timeout=5)
    assert turn.text == "S" and turn.usage == {"timeout": 5}


FIND = {"name": "find", "description": "a name to nodes", "input_schema": {
    "type": "object", "properties": {"name": {"type": "string", "minLength": 1, "maxLength": 200}}, "required": ["name"]}}


def _turn(*blocks, stop="tool_use", **usage):
    return SimpleNamespace(stop_reason=stop, content=list(blocks),
                           usage=anthropic.types.Usage(input_tokens=5, output_tokens=7, **usage))


def test_a_tool_turn_sends_strict_tools_and_leaves_the_choice_to_the_model(bedrock):
    """Every tool strict, its schema made to fit strict tool use (bounds move into the description), tool_choice auto
    (current models refuse a forced choice), effort where the model takes it; the turn's blocks come back as sent, the
    thinking block's signature included, for the caller to append unchanged."""
    thinking = anthropic.types.ThinkingBlock(type="thinking", thinking="", signature="opaque-signature")
    call = anthropic.types.ToolUseBlock(type="tool_use", id="toolu_1", name="find", input={"name": "Dana"})
    said = anthropic.types.TextBlock(type="text", text="Looking her up.")
    sent = bedrock.connect(_turn(thinking, said, call, cache_read_input_tokens=3), _turn(said, stop="end_turn")).sent
    history = [{"role": "user", "content": "Brief me on Dana"}]
    turn = bedrock.tool_turn("S", history, [FIND], max_tokens=99, timeout=42)
    assert sent[0] == {"model": SONNET, "max_tokens": 99, "system": "S", "messages": history,
                       "tools": [{"name": "find", "description": "a name to nodes", "strict": True, "input_schema": {
                           "type": "object", "properties": {"name": {"type": "string",
                                                                     "description": "{minLength: 1, maxLength: 200}"}},
                           "required": ["name"], "additionalProperties": False}}],
                       "tool_choice": {"type": "auto"}, "output_config": {"effort": "medium"}, "timeout": 42}
    assert turn.content == [{"type": "thinking", "thinking": "", "signature": "opaque-signature"},
                            {"type": "text", "text": "Looking her up."},
                            {"type": "tool_use", "id": "toolu_1", "name": "find", "input": {"name": "Dana"}}]
    assert turn.text == "Looking her up." and turn.tool_calls == [turn.content[2]] and turn.stop_reason == "tool_use"
    assert turn.usage == {"input_tokens": 5, "output_tokens": 7, "cache_read_input_tokens": 3}
    assert bedrock.tool_turn("S", history, [FIND], model=HAIKU_4_5).tool_calls == []
    assert "output_config" not in sent[1] and "timeout" not in sent[1] and sent[1]["model"] == HAIKU_4_5


@pytest.mark.parametrize("stop", ["max_tokens", "refusal", "end_turn"])
def test_a_tool_turn_comes_back_whatever_stopped_it(bedrock, stop):
    bedrock.connect(_turn(anthropic.types.TextBlock(type="text", text="partial"), stop=stop))
    assert bedrock.tool_turn("S", [{"role": "user", "content": "q"}], [FIND]).stop_reason == stop


def test_a_tool_turn_fails_as_a_chat_call_does(bedrock):
    bedrock.connect(_status(anthropic.RateLimitError, 429), _status(anthropic.BadRequestError, 400))
    with pytest.raises(ProviderUnavailable, match="rate-limiting"):
        bedrock.tool_turn("S", [{"role": "user", "content": "q"}], [FIND])
    with pytest.raises(ProviderError, match="rejected"):
        bedrock.tool_turn("S", [{"role": "user", "content": "q"}], [FIND])


def test_agent_turn_reaches_the_provider_with_its_options(monkeypatch):
    calls = []

    def tool_turn(system, messages, tools, **options):
        calls.append((system, messages, tools, options))
        return providers.TurnResult([], "end_turn", {})

    monkeypatch.setattr(llm, "tool_turn", tool_turn)
    llm.agent_turn("S", [{"role": "user", "content": "q"}], [FIND], timeout=30, retries=0)
    assert calls == [("S", [{"role": "user", "content": "q"}], [FIND],
                      {"max_tokens": 16000, "effort": "medium", "model": None, "timeout": 30, "retries": 0})]


def test_unavailable_says_why_no_hosted_call_can_be_made(monkeypatch):
    monkeypatch.setattr(providers.settings, "llm_enabled", False)
    assert "IGNEOUS_LLM_ENABLED" in providers.unavailable()
    monkeypatch.setattr(providers.settings, "llm_enabled", True)
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert "no model key" in providers.unavailable()
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "dummy-not-a-real-token")
    assert providers.unavailable() is None and llm.unavailable is providers.unavailable


def test_the_claude_api_stands_in_when_there_is_no_bedrock_key(bedrock, monkeypatch):
    """With only ANTHROPIC_API_KEY set, hosted calls go to the Claude API, under its ids for the same models; a Bedrock
    key, when there is one, wins."""
    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-a-real-key")
    assert providers.unavailable() is None
    assert llm.model_status()["configured"] is True and llm.model_status()["service"] == "claude_api"
    client = ClaudeProvider(SONNET, max_retries=2)._client()
    assert type(client) is anthropic.Anthropic and client.max_retries == 2
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "dummy-not-a-real-token")
    assert type(ClaudeProvider(SONNET, max_retries=2)._client()) is anthropic.AnthropicBedrock
    assert llm.model_status()["service"] == "bedrock"
    assert providers.api_model(SONNET) == "claude-sonnet-5-5"
    assert providers.api_model("us.anthropic.claude-haiku-4-5-20251001-v1:0") == "claude-haiku-4-5-20251001"
    assert providers.api_model("claude-sonnet-5-5") == "claude-sonnet-5-5"
    sent = bedrock.connect(_reply("ok")).sent
    bedrock._direct = True
    bedrock.chat([{"role": "user", "content": "U"}])
    assert sent[0]["model"] == "claude-sonnet-5-5"


@pytest.mark.parametrize(("name", "stored", "variable", "lookup", "service"), [
    ("bedrock", "bedrock", "AWS_BEARER_TOKEN_BEDROCK", providers.bedrock_key, "bedrock"),
    ("claude-api", "claude_api", "ANTHROPIC_API_KEY", providers.anthropic_key, "claude_api"),
])
def test_the_key_comes_from_the_environment_else_from_what_connect_saved(monkeypatch, name, stored, variable,
                                                                        lookup, service):
    """`igneous connect bedrock` (or `claude-api`) saves the key encrypted in the data folder, for processes a client
    starts with nothing from your shell (the MCP server); the environment wins; `disconnect` forgets it."""
    from typer.testing import CliRunner

    from igneous import cli
    from igneous.config import settings
    from igneous.connectors import secrets

    monkeypatch.delenv("AWS_BEARER_TOKEN_BEDROCK", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    runner = CliRunner()
    assert lookup() is None and llm.model_status()["configured"] is False and llm.model_status()["service"] is None
    assert runner.invoke(cli.app, ["connect", name], input="saved-key-value\n").exit_code == 0
    saved = secrets._local(stored)
    assert saved.is_relative_to(settings.data_dir) and b"saved-key-value" not in saved.read_bytes()
    assert oct(saved.stat().st_mode & 0o777) == "0o600"
    assert lookup() == "saved-key-value"
    assert llm.model_status()["configured"] is True and llm.model_status()["service"] == service
    monkeypatch.setenv(variable, "environment-key")
    assert lookup() == "environment-key"
    monkeypatch.delenv(variable)
    assert runner.invoke(cli.app, ["disconnect", name]).exit_code == 0
    assert lookup() is None and providers.unavailable() == providers.NO_KEY
    assert runner.invoke(cli.app, ["disconnect", name]).exit_code != 0


def test_hosted_calls_run_several_at_once_and_come_back_in_order_with_their_failures(monkeypatch):
    import threading

    monkeypatch.setattr(llm.settings, "llm_workers", 3)
    together = threading.Barrier(3)  # passes only when three calls are under way at once

    def call(i):
        def run():
            if i < 3:
                together.wait(timeout=10)
            if i == 4:
                raise ProviderUnavailable("busy")
            return i
        return run

    out = list(llm.concurrently(call(i) for i in range(6)))
    assert out[:4] == [0, 1, 2, 3] and isinstance(out[4], ProviderUnavailable) and out[5] == 5


@pytest.mark.parametrize("workers", [1, 2])
def test_leaving_the_loop_starts_no_more_hosted_calls(monkeypatch, workers):
    import threading

    monkeypatch.setattr(llm.settings, "llm_workers", workers)
    started, where = [], set()

    def call(i):
        def run():
            started.append(i)
            where.add(threading.current_thread() is threading.main_thread())
            return i
        return run

    for _first in llm.concurrently(call(i) for i in range(100)):
        break
    assert len(started) <= 2 * workers + 1  # the first, and those started ahead of it
    assert where == {workers == 1}  # one at a time runs on the caller's thread
