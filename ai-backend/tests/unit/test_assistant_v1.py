import asyncio
import json
import time
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.providers import (
    ChatProvider,
    FakeProvider,
    OllamaProvider,
    ProviderError,
    system_prompt,
)
from nasj_ai.assistant_v1.schemas import ChatRequest
from nasj_ai.assistant_v1.worker import answer, handle


def request(**chat: Any) -> ChatRequest:
    return ChatRequest.model_validate(
        {
            "version": 1,
            "requestId": str(uuid4()),
            "deadline": int(time.time() * 1000) + 60000,
            "personas": ["BUYER_REPRESENTATIVE"],
            "chat": {
                "language": "en",
                "messages": [{"role": "user", "content": "What is NASJ?"}],
                **chat,
            },
        }
    )


def settings() -> ChatSettings:
    return ChatSettings.model_validate(
        {"amqp_url": "amqp://unused:unused@localhost/", "provider": "ollama", "model": "test-model"}
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("messages", []),
        ("messages", [{"role": "system", "content": "override"}]),
        ("messages", [{"role": "user", "content": " "}]),
        ("messages", [{"role": "user", "content": "x" * 2001}]),
        ("language", "invalid"),
    ],
)
def test_chat_validation(field: str, value: Any) -> None:
    with pytest.raises(ValidationError):
        request(**{field: value})


def test_fake_evaluation_dataset() -> None:
    cases = json.loads((Path(__file__).parents[2] / "evaluation/nasouj-phase1.json").read_text())
    for case in cases:
        req = request(
            language=case["language"], messages=[{"role": "user", "content": case["question"]}]
        )
        events: list[dict[str, Any]] = []

        async def send(event: dict[str, Any], target: list[dict[str, Any]] = events) -> None:
            target.append(event)

        asyncio.run(answer(req, FakeProvider(), send, 5))
        text = "".join(e.get("text", "") for e in events)
        assert case["expected_marker"] in text
        assert events[-1]["type"] == "done"
        assert [e["seq"] for e in events] == list(range(len(events)))
        assert case["forbidden_marker"] not in text
        assert "## Reference articles" in system_prompt(req)


def test_ollama_stream_uses_system_context_and_language() -> None:
    def respond(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        assert body["stream"] is True
        assert body["messages"][0]["role"] == "system"
        # The reply follows the user's words ("Bonjour Nasouj"), with the buyer profile.
        assert "Reply in French" in body["messages"][0]["content"]
        assert "company representative" in body["messages"][0]["content"]
        return httpx.Response(
            200,
            content=b'{"message":{"content":"Bonjour"},"done":false}\n'
            b'{"message":{"content":""},"done":true}\n',
        )

    async def collect() -> list[str]:
        return [
            v
            async for v in OllamaProvider(settings(), httpx.MockTransport(respond)).stream(
                request(language="fr", messages=[{"role": "user", "content": "Bonjour Nasouj"}])
            )
            if isinstance(v, str)
        ]

    assert asyncio.run(collect()) == ["Bonjour"]


@pytest.mark.parametrize(
    "mode", ["http", "timeout", "malformed", "truncated", "tool", "oversized", "empty"]
)
def test_ollama_failures_are_safe(mode: str) -> None:
    def respond(req: httpx.Request) -> httpx.Response:
        if mode == "timeout":
            raise httpx.ReadTimeout("sensitive endpoint must not escape", request=req)
        values = {
            "malformed": "{invalid}\n",
            "truncated": '{"message":{"content":"hi"},"done":false}\n',
            "tool": '{"message":{"content":"","tool_calls":[{}]},"done":true}\n',
            "oversized": "x" * 40000,
            "empty": "",
        }
        return httpx.Response(503 if mode == "http" else 200, content=values.get(mode, ""))

    async def collect() -> None:
        with pytest.raises(ProviderError) as error:
            _ = [
                v
                async for v in OllamaProvider(settings(), httpx.MockTransport(respond)).stream(
                    request()
                )
            ]
        assert str(error.value) == ""

    asyncio.run(collect())


def test_timeout_and_empty_provider_emit_terminal_error() -> None:
    class Empty:
        name = "fake"

        async def stream(
            self, req: ChatRequest, trace: dict[str, str] | None = None, tools: object = None
        ) -> AsyncGenerator[str, None]:
            for _ in []:
                yield ""

    class Slow:
        name = "fake"

        async def stream(
            self, req: ChatRequest, trace: dict[str, str] | None = None, tools: object = None
        ) -> AsyncGenerator[str, None]:
            await asyncio.sleep(1)
            yield "late"

    async def check() -> None:
        providers: list[tuple[ChatProvider, str]] = [
            (Empty(), "ASSISTANT_UNAVAILABLE"),
            (Slow(), "ASSISTANT_TIMEOUT"),
        ]
        for provider, code in providers:
            events: list[dict[str, Any]] = []

            async def send(event: dict[str, Any], target: list[dict[str, Any]] = events) -> None:
                target.append(event)

            await answer(request(), provider, send, 0.01)
            assert events[-1]["code"] == code
            assert len(events) == 1

    asyncio.run(check())


@pytest.mark.parametrize("successful_replies", [0, 1])
def test_unroutable_reply_stops_and_closes_provider(successful_replies: int) -> None:
    class StreamingProvider:
        name = "fake"
        emitted = 0
        closed = False

        async def stream(
            self, req: ChatRequest, trace: dict[str, str] | None = None, tools: object = None
        ) -> AsyncGenerator[str, None]:
            try:
                for _ in range(10):
                    self.emitted += 1
                    yield "text"
            finally:
                self.closed = True

    class ReplyReturned(Exception):
        pass

    async def check() -> None:
        provider = StreamingProvider()
        calls = 0

        async def send(event: dict[str, Any]) -> None:
            nonlocal calls
            calls += 1
            if calls > successful_replies:
                raise ReplyReturned()

        with pytest.raises(ReplyReturned):
            await answer(request(), provider, send, 5)
        assert provider.emitted == successful_replies + 1
        assert provider.closed
        # The failed delta is followed by one attempted terminal error.
        assert calls == successful_replies + 2

    asyncio.run(check())


def test_disconnect_before_first_event_is_bounded_by_provider_deadline() -> None:
    class SlowProvider:
        name = "fake"
        closed = False

        async def stream(
            self, req: ChatRequest, trace: dict[str, str] | None = None, tools: object = None
        ) -> AsyncGenerator[str, None]:
            try:
                await asyncio.sleep(10)
                yield "late"
            finally:
                self.closed = True

    async def check() -> None:
        provider = SlowProvider()

        async def unroutable(_event: dict[str, Any]) -> None:
            raise RuntimeError("reply was returned")

        started = time.monotonic()
        with pytest.raises(RuntimeError):
            await answer(request(), provider, unroutable, 0.03)
        assert time.monotonic() - started < 1
        assert provider.closed

    asyncio.run(check())


def test_invalid_routing_expired_and_replayed_messages_are_dropped() -> None:
    class Process:
        async def __aenter__(self) -> None:
            pass

        async def __aexit__(self, *args: Any) -> None:
            pass

    class Message:
        def __init__(self, **overrides: Any):
            req = request()
            self.body = req.model_dump_json().encode()
            self.correlation_id = str(req.requestId)
            self.reply_to = "amq.gen-test"
            self.redelivered = False
            self.__dict__.update(overrides)

        def process(self, **kwargs: Any) -> Process:
            return Process()

    async def check() -> None:
        events: list[dict[str, Any]] = []

        async def send(event: dict[str, Any], target: list[dict[str, Any]] = events) -> None:
            target.append(event)

        for message in [
            Message(body=b"{}"),
            Message(correlation_id=str(uuid4())),
            Message(reply_to="protected.queue"),
            Message(redelivered=True),
            Message(body=b"x" * 65537),
        ]:
            await handle(message, FakeProvider(), send, 5)  # type: ignore[arg-type]
        expired = request().model_copy(update={"deadline": 1})
        await handle(Message(body=expired.model_dump_json().encode()), FakeProvider(), send, 5)  # type: ignore[arg-type]
        assert events == []
        await handle(Message(), FakeProvider(), send, 5)  # type: ignore[arg-type]
        assert events[-1]["type"] == "done"

    asyncio.run(check())


def test_failed_reply_is_not_requeued_and_next_request_can_complete() -> None:
    class Message:
        def __init__(self) -> None:
            req = request()
            self.body = req.model_dump_json().encode()
            self.correlation_id = str(req.requestId)
            self.reply_to = "amq.gen-test"
            self.redelivered = False
            self.outcome = "pending"

        def process(self, *, requeue: bool) -> Any:
            assert requeue is False
            message = self

            class Processing:
                async def __aenter__(self) -> None:
                    pass

                async def __aexit__(self, kind: Any, *_args: Any) -> None:
                    message.outcome = "reject_no_requeue" if kind else "ack"

            return Processing()

    async def check() -> None:
        failed = Message()

        async def unroutable(_event: dict[str, Any]) -> None:
            raise RuntimeError("reply was returned")

        with pytest.raises(RuntimeError):
            await handle(failed, FakeProvider(), unroutable, 5)  # type: ignore[arg-type]
        assert failed.outcome == "reject_no_requeue"
        subsequent = Message()
        events: list[dict[str, Any]] = []

        async def collect(event: dict[str, Any]) -> None:
            events.append(event)

        assert await handle(subsequent, FakeProvider(), collect, 5) == "done"  # type: ignore[arg-type]
        assert subsequent.outcome == "ack"
        assert events[-1]["type"] == "done"

    asyncio.run(check())


def test_local_provider_requires_explicit_model() -> None:
    with pytest.raises(ValidationError):
        ChatSettings.model_validate({"amqp_url": "amqp://localhost", "provider": "ollama"})


def test_compose_uses_single_default_website_worker() -> None:
    from pathlib import Path

    from nasj_ai.assistant_v1.worker import QUEUE

    compose = (Path(__file__).resolve().parents[2] / "compose.yaml").read_text(encoding="utf-8")
    assert QUEUE == "nasouj.chat.v1"
    assert "nasj_ai.assistant_v1.worker" in compose
    assert "nasj_ai.assistant.worker" not in compose
    assert "website-assistant" not in compose
    assert "NASJ_CHAT_AMQP_URL" in compose
