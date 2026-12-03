"""Model access: local FastEmbed models for embeddings and reranking, and Claude for chat: on Amazon Bedrock with a
Bedrock key, else on the Claude API with a Claude API key.

Embedding and reranking run on this computer and send nothing anywhere. Chat is the one hosted call, in two shapes: one
answer (`chat`), and one turn of a conversation with tools (`tool_turn`, for the research agent). Every caller reaches
them through igneous/llm.py, which decides what a prompt may carry. A hosted call fails in one of three ways:
LLMDisabled (hosted calls are off or not configured), ProviderUnavailable (the model can't be reached or used now)
and ProviderError (it gave no usable answer).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import anthropic

from igneous.config import settings


class ProviderError(RuntimeError):
    """The hosted model gave no usable answer: it declined, ran out of tokens, returned no text, or the request was
    rejected."""


class ProviderUnavailable(ProviderError):
    """The hosted model can't be used now: unreachable, rate-limited, failing, or refusing these credentials or this
    model."""


class ProviderTimeout(ProviderUnavailable):
    """The hosted model didn't answer within the time the call allowed."""


class LLMDisabled(ProviderUnavailable):
    """Hosted model calls are turned off (IGNEOUS_LLM_ENABLED=false) or not configured (no model key)."""


@dataclass(frozen=True)
class ChatResult:
    text: str
    usage: dict[str, int]


@dataclass(frozen=True)
class TurnResult:
    """One turn of a conversation with tools. `content` is the assistant message's blocks as the API sent them (text,
    tool calls, thinking with its signature): the caller appends them to the conversation unchanged."""
    content: list[dict]
    stop_reason: str | None  # end_turn, tool_use, max_tokens, refusal, ...
    usage: dict[str, int]

    @property
    def text(self) -> str:
        return "".join(block.get("text", "") for block in self.content if block.get("type") == "text")

    @property
    def tool_calls(self) -> list[dict]:
        """The tool_use blocks: {id, name, input}."""
        return [block for block in self.content if block.get("type") == "tool_use"]


class FastEmbedProvider:
    """Local ONNX embedding model, downloaded into `cache_dir` and loaded on its first request."""

    def __init__(self, model_name: str, batch_size: int, cache_dir: str):
        self.model_name = model_name
        self.batch_size = batch_size
        self.cache_dir = cache_dir
        self._instance: Any | None = None

    def _model(self):
        if self._instance is None:
            from fastembed import TextEmbedding

            self._instance = TextEmbedding(self.model_name, cache_dir=self.cache_dir)
        return self._instance

    def embed(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        if not texts:
            return []
        encoder = self._model()
        vectors = encoder.query_embed(texts) if query else encoder.embed(texts, batch_size=self.batch_size)
        return [vector.tolist() for vector in vectors]


class CrossEncoderProvider:
    """Local ONNX cross-encoder for relevance scores aligned with ``docs``, downloaded into `cache_dir`."""

    def __init__(self, model_name: str, batch_size: int, cache_dir: str):
        self.model_name = model_name
        self.batch_size = batch_size
        self.cache_dir = cache_dir
        self._instance: Any | None = None

    def _model(self):
        if self._instance is None:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            self._instance = TextCrossEncoder(self.model_name, cache_dir=self.cache_dir)
        return self._instance

    def rerank(self, query: str, docs: list[str]) -> list[float]:
        if not docs:
            return []
        return [float(score) for score in self._model().rerank(query, docs, batch_size=self.batch_size)]


# A Claude model id, on Bedrock or not: "us.anthropic.claude-sonnet-5-5", "claude-haiku-4-5-20251001-v1:0", or the
# older "claude-3-5-haiku-20241022". A minor version is one digit, so a date never reads as one.
_CLAUDE = re.compile(r"claude-(?:(?P<family>opus|sonnet|haiku)-(?P<major>\d+)(?:-(?P<minor>\d)(?!\d))?"
                     r"|(?P<legacy>\d)(?:-\d(?!\d))?-(?:opus|sonnet|haiku))")


def accepts_effort(model_id: str) -> bool:
    """Whether a model takes `output_config.effort`. Opus 4.5 and every model from 4.6 on do; Sonnet 4.5, Haiku 4.5
    and earlier models reject it with a 400. A model id this can't read (a custom inference profile ARN) is assumed
    to be a current model, which takes it."""
    m = _CLAUDE.search(model_id)
    if m is None:
        return True
    if m["legacy"]:
        return False
    version = (int(m["major"]), int(m["minor"] or 0))
    return version >= (4, 6) or (m["family"] == "opus" and version >= (4, 5))


def bedrock_key() -> str | None:
    """The Bedrock API key: AWS_BEARER_TOKEN_BEDROCK in the environment, else the one `igneous connect bedrock` saved
    (encrypted in the data folder), so a process its own client starts (the MCP server) finds it too."""
    from igneous.connectors import secrets

    return os.environ.get("AWS_BEARER_TOKEN_BEDROCK") or secrets.load_local("bedrock")


def anthropic_key() -> str | None:
    """A Claude API key, used when there is no Bedrock key: ANTHROPIC_API_KEY in the environment, else the one
    `igneous connect claude-api` saved (encrypted in the data folder)."""
    from igneous.connectors import secrets

    return os.environ.get("ANTHROPIC_API_KEY") or secrets.load_local("claude_api")


def service() -> str | None:
    """Which service hosted calls go to: "bedrock" when there is a Bedrock key, else "claude_api" when there is a
    Claude API key, else None."""
    return "bedrock" if bedrock_key() else "claude_api" if anthropic_key() else None


def api_model(model_id: str) -> str:
    """The Claude API's id for a Bedrock model id: no region or vendor prefix, no version suffix
    ("us.anthropic.claude-sonnet-5-5" → "claude-sonnet-5-5"; "…claude-haiku-4-5-20251001-v1:0" → "claude-haiku-4-5-20251001").
    An id that is already the API's comes back as it is."""
    return re.sub(r"-v\d+:\d+$", "", re.sub(r"^(?:[a-z]+\.)?anthropic\.", "", model_id))


TURNED_OFF = "model calls are turned off (IGNEOUS_LLM_ENABLED=false)"
NO_KEY = ("no model key: save a Bedrock key with `igneous connect bedrock` or a Claude API key with `igneous connect "
          "claude-api`, or set AWS_BEARER_TOKEN_BEDROCK or ANTHROPIC_API_KEY")


def unavailable() -> str | None:
    """Why no hosted call can be made now (they are turned off, or there is no key), or None: what a caller that
    starts paid work in the background checks before it starts."""
    if not settings.llm_enabled:
        return TURNED_OFF
    if service() is None:
        return NO_KEY
    return None


def strict(tool: dict) -> dict:
    """A tool definition the model must call exactly as its schema says (`strict`): the schema made to fit strict tool
    use, whose bounds (a maximum, a length) move into its description."""
    return {"name": tool["name"], "description": tool.get("description") or "",
            "input_schema": anthropic.transform_schema(tool["input_schema"]), "strict": True}


def _usage(usage: Any) -> dict[str, int]:
    out = {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens}
    for cached in ("cache_creation_input_tokens", "cache_read_input_tokens"):
        if getattr(usage, cached, None):
            out[cached] = getattr(usage, cached)
    return out


class ClaudeProvider:
    """Claude through the Anthropic SDK: on Amazon Bedrock with a Bedrock key, else on the Claude API with a Claude API
    key (the same models, under the API's ids). The SDK retries connection errors and 408, 409, 429 and
    5xx responses, with backoff, up to IGNEOUS_HOSTED_RETRIES times; nothing here retries again."""

    def __init__(self, model_name: str, max_retries: int):
        self.model_name = model_name
        self.max_retries = max_retries
        self._instance: anthropic.AnthropicBedrock | anthropic.Anthropic | None = None
        self._direct = False  # the Claude API rather than Bedrock: model ids take the API's form

    def _client(self) -> anthropic.AnthropicBedrock | anthropic.Anthropic:
        if not settings.llm_enabled:
            raise LLMDisabled(TURNED_OFF)
        if self._instance is None:
            if token := bedrock_key():
                self._instance = anthropic.AnthropicBedrock(aws_region=os.environ.get("AWS_REGION", "us-east-1"),
                                                            api_key=token, max_retries=self.max_retries)
            elif key := anthropic_key():
                self._instance = anthropic.Anthropic(api_key=key, max_retries=self.max_retries)
                self._direct = True
            else:
                raise LLMDisabled(NO_KEY)
        return self._instance

    def chat(self, messages: list[dict[str, Any]], schema: dict | None = None, *, max_tokens: int = 4000,
             effort: str = "low", model: str | None = None, timeout: float | None = None,
             retries: int | None = None) -> ChatResult:
        """One chat call. `timeout` bounds each attempt in seconds, and `retries` replaces IGNEOUS_HOSTED_RETRIES for
        this call (a caller with a time budget of its own)."""
        system = "\n\n".join(str(message["content"]) for message in messages if message["role"] == "system")
        conversation = [message for message in messages if message["role"] != "system"]
        if not conversation:
            raise ValueError("chat requires at least one non-system message")
        model_id = model or self.model_name
        output_config: dict[str, Any] = {"effort": effort} if accepts_effort(model_id) else {}
        if schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        kwargs: dict[str, Any] = {"model": model_id, "max_tokens": max_tokens, "messages": conversation}
        if output_config:
            kwargs["output_config"] = output_config
        if system:
            kwargs["system"] = system
        if timeout is not None:
            kwargs["timeout"] = timeout
        response = self._send(kwargs, retries)
        if response.stop_reason == "refusal":
            raise ProviderError(f"{model_id} declined to answer")
        if response.stop_reason == "max_tokens":
            raise ProviderError(f"{model_id}'s answer was cut off at max_tokens={max_tokens}")
        text = "".join(block.text for block in response.content if block.type == "text")
        if not text.strip():
            raise ProviderError(f"{model_id} returned no text (stop reason: {response.stop_reason})")
        return ChatResult(text, {"input_tokens": response.usage.input_tokens,
                                 "output_tokens": response.usage.output_tokens})

    def tool_turn(self, system: str, messages: list[dict[str, Any]], tools: list[dict], *, max_tokens: int = 16000,
                  effort: str = "medium", model: str | None = None, timeout: float | None = None,
                  retries: int | None = None) -> TurnResult:
        """One turn of a conversation with `tools`, each made strict, and the choice of whether to call one left to
        the model (tool_choice auto: current models refuse a forced choice). The turn comes back whatever its stop
        reason, a cut-off or a refusal included: what that means for a conversation is the caller's to decide.
        `timeout` bounds each attempt in seconds, and `retries` replaces IGNEOUS_HOSTED_RETRIES for this turn."""
        model_id = model or self.model_name
        kwargs: dict[str, Any] = {"model": model_id, "max_tokens": max_tokens, "system": system,
                                  "messages": messages, "tools": [strict(tool) for tool in tools],
                                  "tool_choice": {"type": "auto"}}
        if accepts_effort(model_id):
            kwargs["output_config"] = {"effort": effort}
        if timeout is not None:
            kwargs["timeout"] = timeout
        response = self._send(kwargs, retries)
        return TurnResult([block.to_dict(mode="json") for block in response.content], response.stop_reason,
                          _usage(response.usage))

    def _send(self, kwargs: dict[str, Any], retries: int | None = None):
        """messages.create, its failures as the provider's errors; `retries`, when given, for this call only."""
        client = self._client()
        if self._direct:
            kwargs = {**kwargs, "model": api_model(kwargs["model"])}
        model_id, where = kwargs["model"], ("the Claude API" if self._direct else "Bedrock")
        if retries is not None:
            client = client.with_options(max_retries=retries)
        try:
            return client.messages.create(**kwargs)
        except anthropic.APITimeoutError as e:  # the SDK has already retried, unless told not to
            raise ProviderTimeout(f"{model_id} on {where} didn't answer in time") from e
        except anthropic.APIConnectionError as e:  # the SDK has already retried, unless told not to
            raise ProviderUnavailable(f"couldn't reach {model_id} on {where}: {e}") from e
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError) as e:
            raise ProviderUnavailable(f"{where} refused {model_id} for these credentials ({e.status_code}): "
                                      f"{e.message}") from e
        except anthropic.RateLimitError as e:
            raise ProviderUnavailable(f"{where} is rate-limiting {model_id}; try again shortly") from e
        except anthropic.APIStatusError as e:
            if e.status_code >= 500:
                raise ProviderUnavailable(f"{where} failed on {model_id} ({e.status_code}); try again shortly") from e
            raise ProviderError(f"{where} rejected the request to {model_id} ({e.status_code}): {e.message}") from e
        except anthropic.APIError as e:  # a response the SDK couldn't read
            raise ProviderError(f"unreadable response from {model_id}: {e}") from e


@lru_cache(maxsize=1)
def _embedder() -> FastEmbedProvider:
    return FastEmbedProvider(settings.embedding_model, settings.embedding_batch_size, settings.models_dir)


@lru_cache(maxsize=1)
def _reranker() -> CrossEncoderProvider:
    return CrossEncoderProvider(settings.reranker_model, settings.rerank_batch_size, settings.models_dir)


@lru_cache(maxsize=1)
def _chat_model() -> ClaudeProvider:
    return ClaudeProvider(settings.llm_model, settings.hosted_retries)


def embed(texts: list[str], *, query: bool = False) -> list[list[float]]:
    return _embedder().embed(texts, query=query)


def chat(messages: list[dict[str, Any]], schema: dict | None = None, **options: Any) -> ChatResult:
    return _chat_model().chat(messages, schema, **options)


def tool_turn(system: str, messages: list[dict[str, Any]], tools: list[dict], **options: Any) -> TurnResult:
    return _chat_model().tool_turn(system, messages, tools, **options)


def rerank(query: str, docs: list[str]) -> list[float]:
    return _reranker().rerank(query, docs)
