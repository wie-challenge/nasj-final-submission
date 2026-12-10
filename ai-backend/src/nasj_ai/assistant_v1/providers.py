import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any, Protocol

import httpx

from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.prompt import after_tools_note, build_system_prompt
from nasj_ai.assistant_v1.safeguards import (
    BudgetExceededError,
    BudgetGuard,
    redact_secrets_and_emails,
    redact_sensitive_text,
)
from nasj_ai.assistant_v1.schemas import ChatRequest
from nasj_ai.assistant_v1.tools import (
    KNOWN_TOOLS,
    ToolAction,
    ToolImage,
    ToolsDone,
    ToolSession,
    ToolStatus,
)

# What a provider yields: answer text, a ToolStatus while a tool runs, a ToolImage once
# draw_gift_idea saved a picture, or a ToolAction (agent mode proposal).
Chunk = str | ToolStatus | ToolImage | ToolAction | ToolsDone
# Text held back in a round where the model may still call a tool (see OpenAICompatibleProvider).
HOLD_CHARS = 120
MAX_CALLS_PER_ROUND = 8


class ProviderError(Exception):
    """Safe provider failure; underlying errors and prompts must not be logged."""


class ChatProvider(Protocol):
    name: str

    def stream(
        self,
        request: ChatRequest,
        trace: dict[str, str] | None = None,
        tools: ToolSession | None = None,
    ) -> AsyncGenerator[Chunk, None]: ...


def system_prompt(
    request: ChatRequest, tools_on: bool = False, offered: frozenset[str] | None = None
) -> str:
    """Role profile, language rules, data access and reference articles (see prompt.py)."""
    return build_system_prompt(request, tools_on=tools_on, offered=offered)


def with_file_notes(request: ChatRequest, messages: list[dict[str, Any]]) -> None:
    """Put what was read from attached files after the last user message, as data.

    Only emails and secrets are redacted here: the phone-number pattern would also erase
    invoice amounts such as "28.000 560.000", and the file itself already went to the
    vision model on the same provider.
    """
    if request.file_notes and messages and messages[-1]["role"] == "user":
        notes = redact_secrets_and_emails(request.file_notes)
        messages[-1] = {**messages[-1], "content": f"{messages[-1]['content']}\n\n{notes}"}


class FakeProvider:
    name = "fake"

    async def stream(
        self,
        request: ChatRequest,
        trace: dict[str, str] | None = None,
        tools: ToolSession | None = None,
    ) -> AsyncGenerator[Chunk, None]:
        replies = {
            "en": "[Test provider] I am Nasouj. I do not yet have verified NASJ documentation "
            "or access to your platform records. Please contact NASJ support for confirmation.",
            "fr": "[Fournisseur de test] Je suis Nasouj. Je ne dispose pas encore de documentation "
            "NASJ vérifiée ni d'accès à vos données. Contactez le support NASJ pour confirmer.",
            "ar": "[مزود تجريبي] أنا نسوج. لا تتوفر لدي بعد وثائق ناسج موثقة أو إمكانية الوصول "
            "إلى سجلاتك. يرجى التواصل مع دعم ناسج للتأكد من المعلومات.",
        }
        for word in replies[request.chat.language].split():
            yield word + " "


class OllamaProvider:
    name = "ollama"

    def __init__(self, settings: ChatSettings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.transport = transport

    async def stream(
        self,
        request: ChatRequest,
        trace: dict[str, str] | None = None,
        tools: ToolSession | None = None,
    ) -> AsyncGenerator[Chunk, None]:
        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt(request)}]
        messages.extend(m.model_dump() for m in request.chat.messages)
        with_file_notes(request, messages)
        length = 0
        try:
            async with (
                httpx.AsyncClient(
                    timeout=self.settings.provider_timeout_seconds,
                    trust_env=False,
                    transport=self.transport,
                ) as client,
                client.stream(
                    "POST",
                    self.settings.ollama_url.rstrip("/") + "/api/chat",
                    json={
                        "model": self.settings.model,
                        "messages": messages,
                        "stream": True,
                        "options": {"num_predict": 1024, "num_ctx": 8192},
                    },
                ) as response,
            ):
                response.raise_for_status()
                # Bound raw line buffering as well as the resulting model text.
                pending = b""
                async for chunk in response.aiter_bytes(chunk_size=4096):
                    pending += chunk
                    while b"\n" in pending:
                        line, pending = pending.split(b"\n", 1)
                        if len(line) > 32768:
                            raise ProviderError()
                        if not line.strip():
                            continue
                        text, done = self.parse(line)
                        length += len(text)
                        if length > 16000:
                            raise ProviderError()
                        if text:
                            yield text
                        if done:
                            return
                    if len(pending) > 32768:
                        raise ProviderError()
                if pending:
                    text, done = self.parse(pending)
                    if length + len(text) > 16000:
                        raise ProviderError()
                    if text:
                        yield text
                    if done:
                        return
                raise ProviderError()  # Truncated stream is never reported as success.
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise ProviderError() from error

    @staticmethod
    def parse(line: bytes) -> tuple[str, bool]:
        value = json.loads(line)
        if not isinstance(value, dict) or "error" in value or type(value.get("done")) is not bool:
            raise ProviderError()
        message = value.get("message")
        if not isinstance(message, dict) or message.get("tool_calls"):
            raise ProviderError()
        text = message.get("content")
        if not isinstance(text, str) or len(text) > 4096:
            raise ProviderError()
        return text, value["done"]


class OpenAICompatibleProvider:
    """External HTTPS OpenAI-compatible SSE provider with PII redaction and budget guard.

    With a ToolSession, it runs the tool loop: the model may ask for read tools (at most
    ``max_tool_rounds`` rounds); their results go back to the model as data; then it answers.
    Text is held back for the first HOLD_CHARS characters of a round where tools are offered,
    so a short "let me check" before a tool call is dropped instead of shown.
    """

    name = "openai_compatible"

    def __init__(
        self,
        settings: ChatSettings,
        transport: httpx.AsyncBaseTransport | None = None,
        budget_guard: BudgetGuard | None = None,
        model: str | None = None,
    ) -> None:
        assert settings.api_key is not None
        self.settings = settings
        self.transport = transport
        self.model = model or settings.model
        self.budget_guard = budget_guard or budget_guard_for(settings)

    async def stream(
        self,
        request: ChatRequest,
        trace: dict[str, str] | None = None,
        tools: ToolSession | None = None,
    ) -> AsyncGenerator[Chunk, None]:
        specs = await tools.specs() if tools is not None else []
        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": system_prompt(
                    request, tools_on=bool(specs), offered=tools.offered if tools else None
                ),
            }
        ]
        recent_messages = request.chat.messages[-self.settings.max_history_messages :]
        for message in recent_messages:
            messages.append(
                {"role": message.role, "content": redact_sensitive_text(message.content)}
            )
        with_file_notes(request, messages)
        for round_index in range(self.settings.max_tool_rounds + 1):
            may_call = (
                tools is not None
                and bool(specs)
                and tools.can_call()
                and round_index < self.settings.max_tool_rounds
            )
            held: list[str] = []
            released = not may_call
            calls: dict[int, dict[str, str]] = {}
            async for text, fragments in self._completion(messages, specs, may_call):
                if fragments and not released:
                    self._merge(calls, fragments)
                if not text:
                    continue
                if released:
                    yield text
                    continue
                held.append(text)
                if not calls and sum(len(part) for part in held) > HOLD_CHARS:
                    # Long enough to be the answer itself: stop holding, later calls are ignored.
                    released = True
                    yield "".join(held)
                    held.clear()
            if calls and not released and tools is not None:
                ordered = [calls[index] for index in sorted(calls)]
                for name in dict.fromkeys(call["name"] for call in ordered):
                    if name in KNOWN_TOOLS:
                        yield ToolStatus(name)
                results = await asyncio.gather(
                    *(tools.call(call["name"], call["arguments"]) for call in ordered)
                )
                for image in tools.take_images():
                    yield image
                for action in tools.take_actions():
                    yield action
                yield ToolsDone()
                messages.append(
                    {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": call["id"],
                                "type": "function",
                                "function": {
                                    "name": call["name"],
                                    "arguments": call["arguments"] or "{}",
                                },
                            }
                            for call in ordered
                        ],
                    }
                )
                messages.extend(
                    {"role": "tool", "tool_call_id": call["id"], "content": result}
                    for call, result in zip(ordered, results, strict=True)
                )
                messages[-1]["content"] += after_tools_note(request)
                if trace is not None:
                    trace["tools"] = trace.get("tools", "") + "".join(
                        f"{call['name']}," for call in ordered
                    )
                continue
            if held:
                yield "".join(held)
            return

    @staticmethod
    def _merge(calls: dict[int, dict[str, str]], fragments: list[dict[str, Any]]) -> None:
        for fragment in fragments:
            index = fragment.get("index", 0)
            if not isinstance(index, int) or not 0 <= index < MAX_CALLS_PER_ROUND:
                raise ProviderError()
            call = calls.setdefault(
                index, {"id": f"call_{index}", "name": "", "arguments": "", "named": ""}
            )
            if isinstance(fragment.get("id"), str) and fragment["id"]:
                call["id"] = fragment["id"][:64]
            function = fragment.get("function") or {}
            if not isinstance(function, dict):
                raise ProviderError()
            name = function.get("name")
            if isinstance(name, str) and name and not call["named"]:
                call["name"], call["named"] = name[:64], "1"
            arguments = function.get("arguments")
            if isinstance(arguments, str):
                call["arguments"] += arguments
                if len(call["arguments"]) > 4000:
                    raise ProviderError()

    async def _completion(
        self, messages: list[dict[str, Any]], specs: list[dict[str, Any]], may_call: bool
    ) -> AsyncGenerator[tuple[str, list[dict[str, Any]]], None]:
        """One streamed model call: yields (text, tool-call fragments)."""
        prompt_bytes = sum(len(json.dumps(m, ensure_ascii=False).encode("utf-8")) for m in messages)
        try:
            reservation = await self.budget_guard.reserve_request(
                prompt_bytes=prompt_bytes,
                max_output_tokens=self.settings.max_output_tokens,
            )
        except BudgetExceededError as error:
            raise ProviderError() from error

        length = 0
        output_bytes = 0
        saw_done = False
        usage_prompt_tokens: int | None = None
        usage_completion_tokens: int | None = None
        api_key = self.settings.api_key.get_secret_value() if self.settings.api_key else ""
        endpoint = self.settings.api_base_url.rstrip("/") + "/chat/completions"
        offered = bool(specs)

        def accept(line: bytes) -> tuple[str, list[dict[str, Any]], bool]:
            nonlocal length, output_bytes, usage_prompt_tokens, usage_completion_tokens
            text, done, p_tok, c_tok, fragments = self.parse_sse_line(line, tools_offered=offered)
            if p_tok is not None:
                usage_prompt_tokens = p_tok
            if c_tok is not None:
                usage_completion_tokens = c_tok
            if text:
                length += len(text)
                output_bytes += len(text.encode("utf-8"))
                if length > 16000:
                    raise ProviderError()
            # A call offered with tool_choice "none" is ignored rather than run.
            return text, fragments if may_call else [], done

        try:
            async with (
                httpx.AsyncClient(
                    timeout=self.settings.provider_timeout_seconds,
                    trust_env=False,
                    transport=self.transport,
                ) as client,
                client.stream(
                    "POST",
                    endpoint,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json=self.request_body(messages, specs, may_call),
                ) as response,
            ):
                response.raise_for_status()
                pending = b""
                async for chunk in response.aiter_bytes(chunk_size=4096):
                    pending += chunk
                    while b"\n" in pending:
                        line, pending = pending.split(b"\n", 1)
                        if len(line) > 32768:
                            raise ProviderError()
                        text, fragments, done = accept(line)
                        if text or fragments:
                            yield text, fragments
                        if done:
                            saw_done = True
                            return
                    if len(pending) > 32768:
                        raise ProviderError()
                if pending:
                    text, fragments, done = accept(pending)
                    if text or fragments:
                        yield text, fragments
                    if done:
                        saw_done = True
                        return
                if not saw_done:
                    raise ProviderError()  # Truncated stream is never reported as success.
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise ProviderError() from error
        finally:
            await self.budget_guard.reconcile_usage(
                reservation,
                output_chars=length,
                output_bytes=output_bytes,
                prompt_tokens=usage_prompt_tokens,
                completion_tokens=usage_completion_tokens,
            )

    def request_body(
        self,
        messages: list[dict[str, Any]],
        specs: list[dict[str, Any]] | None = None,
        may_call: bool = False,
    ) -> dict[str, object]:
        body: dict[str, object] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.settings.max_output_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
            "store": False,
        }
        if specs:
            # Once the call budget is spent, tools stay declared (the history refers to them)
            # but the model must answer in text.
            body["tools"] = specs
            body["tool_choice"] = "auto" if may_call else "none"
        if self.settings.disable_thinking:
            body["chat_template_kwargs"] = {"enable_thinking": False}
        return body

    @staticmethod
    def parse_sse_line(
        raw_line: bytes, tools_offered: bool = False
    ) -> tuple[str, bool, int | None, int | None, list[dict[str, Any]]]:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith(b":"):
            return "", False, None, None, []
        if not stripped.startswith(b"data:"):
            raise ProviderError()
        payload = stripped[5:].strip()
        if payload == b"[DONE]":
            return "", True, None, None, []
        value = json.loads(payload)
        if not isinstance(value, dict) or "error" in value:
            raise ProviderError()
        usage = value.get("usage")
        p_tok: int | None = None
        c_tok: int | None = None
        if isinstance(usage, dict):
            raw_p = usage.get("prompt_tokens")
            raw_c = usage.get("completion_tokens")
            if isinstance(raw_p, int) and raw_p >= 0:
                p_tok = raw_p
            if isinstance(raw_c, int) and raw_c >= 0:
                c_tok = raw_c
        choices = value.get("choices")
        if not isinstance(choices, list):
            raise ProviderError()
        if not choices:
            # Final usage-only SSE chunk may carry empty choices alongside usage.
            return "", False, p_tok, c_tok, []
        if not isinstance(choices[0], dict):
            raise ProviderError()
        choice = choices[0]
        delta = choice.get("delta") or {}
        if not isinstance(delta, dict):
            raise ProviderError()
        fragments = delta.get("tool_calls") or []
        if fragments and (not tools_offered or not isinstance(fragments, list)):
            raise ProviderError()  # A tool call we never offered.
        if not all(isinstance(f, dict) for f in fragments):
            raise ProviderError()
        text = delta.get("content") or ""
        if not isinstance(text, str) or len(text) > 4096:
            raise ProviderError()
        finish_reason = choice.get("finish_reason")
        allowed = ("stop", "length", "tool_calls") if tools_offered else ("stop", "length")
        if finish_reason is not None and finish_reason not in allowed:
            raise ProviderError()
        return text, False, p_tok, c_tok, fragments


def budget_guard_for(settings: ChatSettings) -> BudgetGuard:
    return BudgetGuard(
        max_requests_per_minute=settings.max_requests_per_minute,
        max_requests_per_day=settings.max_requests_per_day,
        max_daily_output_chars=settings.max_daily_output_chars,
        max_daily_spend_usd=settings.max_daily_spend_usd,
        input_cost_per_1m_tokens_usd=settings.input_cost_per_1m_tokens_usd,
        output_cost_per_1m_tokens_usd=settings.output_cost_per_1m_tokens_usd,
        state_path=settings.quota_state_path,
    )


def make_provider(settings: ChatSettings) -> ChatProvider:
    if settings.provider == "fake":
        return FakeProvider()
    if settings.provider == "ollama":
        return OllamaProvider(settings)
    from nasj_ai.assistant_v1.router import ModelRouter, Tier

    # Both models share one budget: they spend the same API key's quota.
    guard = budget_guard_for(settings)
    tiers = [
        Tier(
            "primary",
            OpenAICompatibleProvider(settings, budget_guard=guard),
            settings.primary_first_token_seconds,
        )
    ]
    if settings.fallback_model.strip():
        tiers.append(
            Tier(
                "fallback",
                OpenAICompatibleProvider(
                    settings, budget_guard=guard, model=settings.fallback_model.strip()
                ),
                settings.fallback_first_token_seconds,
            )
        )
    return ModelRouter(tiers, tool_round_seconds=settings.tool_round_seconds)
