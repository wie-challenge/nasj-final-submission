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
    FakeProvider,
    OpenAICompatibleProvider,
    ProviderError,
    make_provider,
)
from nasj_ai.assistant_v1.router import CircuitBreaker, ModelRouter, Tier
from nasj_ai.assistant_v1.schemas import ChatRequest
from nasj_ai.assistant_v1.worker import DONE_PROVIDERS, answer

FIXTURE = Path(__file__).parents[1] / "fixtures" / "assistant_v1_events.json"


def request() -> ChatRequest:
    return ChatRequest.model_validate(
        {
            "version": 1,
            "requestId": str(uuid4()),
            "deadline": int(time.time() * 1000) + 60000,
            "personas": ["BUYER_REPRESENTATIVE"],
            "chat": {"language": "en", "messages": [{"role": "user", "content": "Hi"}]},
        }
    )


def settings(**overrides: Any) -> ChatSettings:
    payload: dict[str, Any] = {
        "amqp_url": "amqp://unused:unused@localhost/",
        "provider": "openai_compatible",
        "api_key": "nvapi-test-secret-key-1234567890",
        "model": "primary-model",
        "fallback_model": "fallback-model",
    }
    payload.update(overrides)
    return ChatSettings.model_validate(payload)


def sse(*texts: str) -> bytes:
    lines = [
        json.dumps({"choices": [{"delta": {"content": t}, "finish_reason": None}]}) for t in texts
    ]
    return b"".join(f"data: {line}\n\n".encode() for line in lines) + b"data: [DONE]\n\n"


class Scripted:
    """Test provider: fails, stalls or streams, and counts calls."""

    def __init__(self, name: str, mode: str = "ok", texts: tuple[str, ...] = ("Hello",)) -> None:
        self.name = name
        self.mode = mode
        self.texts = texts
        self.calls = 0

    async def stream(
        self, request: ChatRequest, trace: dict[str, str] | None = None, tools: object = None
    ) -> AsyncGenerator[str, None]:
        self.calls += 1
        if self.mode == "fail":
            raise ProviderError()
        if self.mode == "stall":
            await asyncio.sleep(5)
        if self.mode == "empty":
            return
        for index, text in enumerate(self.texts):
            if self.mode == "fail_after_first" and index == 1:
                raise ProviderError()
            yield text


async def run(provider: Any) -> tuple[str, list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []

    async def send(event: dict[str, Any]) -> None:
        events.append(event)

    outcome = await answer(request(), provider, send, 10.0)
    return outcome, events


def text_of(events: list[dict[str, Any]]) -> str:
    return "".join(e.get("text", "") for e in events if e["type"] == "delta")


def test_primary_answers_and_done_reports_primary() -> None:
    primary, fallback = Scripted("a", texts=("Hello", " there")), Scripted("b")
    router = ModelRouter([Tier("primary", primary, 1), Tier("fallback", fallback, 1)])
    outcome, events = asyncio.run(run(router))
    assert outcome == "done"
    assert text_of(events) == "Hello there"
    assert events[-1] == {**events[-1], "type": "done", "provider": "primary"}
    assert fallback.calls == 0


@pytest.mark.parametrize("mode", ["fail", "stall", "empty"])
def test_failure_before_first_token_moves_to_fallback(mode: str) -> None:
    primary, fallback = Scripted("a", mode=mode), Scripted("b", texts=("From fallback",))
    router = ModelRouter([Tier("primary", primary, 0.2), Tier("fallback", fallback, 1)])
    outcome, events = asyncio.run(run(router))
    assert outcome == "done"
    assert text_of(events) == "From fallback"
    assert events[-1]["provider"] == "fallback"


def test_failure_after_first_token_is_an_error_not_a_second_answer() -> None:
    primary = Scripted("a", mode="fail_after_first", texts=("Part one", "never"))
    fallback = Scripted("b", texts=("Other answer",))
    router = ModelRouter([Tier("primary", primary, 1), Tier("fallback", fallback, 1)])
    outcome, events = asyncio.run(run(router))
    assert outcome == "unavailable"
    assert text_of(events) == "Part one"
    assert events[-1]["type"] == "error"
    assert fallback.calls == 0


def test_all_tiers_failing_is_unavailable_before_any_text() -> None:
    router = ModelRouter(
        [Tier("primary", Scripted("a", "fail"), 1), Tier("fallback", Scripted("b", "fail"), 1)]
    )
    outcome, events = asyncio.run(run(router))
    assert outcome == "unavailable"
    assert [e["type"] for e in events] == ["error"]
    assert events[0]["code"] == "ASSISTANT_UNAVAILABLE"


def test_circuit_breaker_skips_a_failing_primary_then_recovers() -> None:
    now = [0.0]
    breaker = CircuitBreaker(threshold=3, window_seconds=60, cooldown_seconds=60)
    breaker.clock = lambda: now[0]
    primary, fallback = Scripted("a", "fail"), Scripted("b")
    router = ModelRouter([Tier("primary", primary, 1, breaker), Tier("fallback", fallback, 1)])
    for _ in range(3):
        asyncio.run(run(router))
    assert primary.calls == 3 and breaker.is_open()
    asyncio.run(run(router))
    assert primary.calls == 3  # skipped while open
    now[0] = 61.0
    primary.mode = "ok"
    _, events = asyncio.run(run(router))
    assert primary.calls == 4
    assert events[-1]["provider"] == "primary"


def test_openai_requests_use_each_tier_model_and_disable_thinking() -> None:
    seen: list[dict[str, Any]] = []

    def respond(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        seen.append(body)
        if body["model"] == "primary-model":
            return httpx.Response(503, content=b"overloaded")
        return httpx.Response(200, content=sse("Salut"))

    s = settings()
    transport = httpx.MockTransport(respond)
    router = make_provider(s)
    assert isinstance(router, ModelRouter)
    for tier in router.tiers:
        assert isinstance(tier.provider, OpenAICompatibleProvider)
        tier.provider.transport = transport
    # One budget for both models, because they spend the same key.
    first, second = (t.provider for t in router.tiers)
    assert isinstance(first, OpenAICompatibleProvider)
    assert isinstance(second, OpenAICompatibleProvider)
    assert first.budget_guard is second.budget_guard

    outcome, events = asyncio.run(run(router))
    assert outcome == "done" and events[-1]["provider"] == "fallback"
    assert [b["model"] for b in seen] == ["primary-model", "fallback-model"]
    assert all(b["chat_template_kwargs"] == {"enable_thinking": False} for b in seen)


def test_thinking_flag_can_be_left_to_the_model() -> None:
    provider = OpenAICompatibleProvider(settings(disable_thinking=False))
    assert "chat_template_kwargs" not in provider.request_body([])


def test_no_fallback_model_means_single_tier() -> None:
    router = make_provider(settings(fallback_model=""))
    assert isinstance(router, ModelRouter)
    assert [t.label for t in router.tiers] == ["primary"]


def test_fallback_must_differ_from_primary() -> None:
    with pytest.raises(ValidationError):
        settings(fallback_model="primary-model")


def test_done_label_is_always_accepted_by_the_website_contract() -> None:
    outcome, events = asyncio.run(run(FakeProvider()))
    assert events[-1]["provider"] == "fake"
    direct = OpenAICompatibleProvider(
        settings(), transport=httpx.MockTransport(lambda _: httpx.Response(200, content=sse("x")))
    )
    _, events = asyncio.run(run(direct))
    assert events[-1]["provider"] in DONE_PROVIDERS


def test_contract_fixture_covers_every_done_provider() -> None:
    """The website validates this same file with Zod (assistant-contract.test.ts)."""
    events = json.loads(FIXTURE.read_text(encoding="utf-8"))
    done = {e["provider"] for e in events if e["type"] == "done"}
    assert done == set(DONE_PROVIDERS)
    assert {e["type"] for e in events} == {"delta", "status", "image", "action", "done", "error"}


@pytest.mark.parametrize(
    "chunks,expected",
    [
        (("Open __Your orders__ now",), "Open Your orders now"),
        (("Open _", "_Your orders_", "_ now"), "Open Your orders now"),
        (("Open **Your orders** now",), "Open **Your orders** now"),
        (("snake_case stays",), "snake_case stays"),
        (("ends with an underscore _",), "ends with an underscore _"),
    ],
)
def test_underscore_bold_is_removed_even_across_chunks(
    chunks: tuple[str, ...], expected: str
) -> None:
    outcome, events = asyncio.run(run(Scripted("a", texts=chunks)))
    assert outcome == "done"
    assert text_of(events) == expected
    assert all(e["text"] for e in events if e["type"] == "delta")


def test_output_of_only_markers_counts_as_empty() -> None:
    outcome, events = asyncio.run(run(Scripted("a", texts=("__",))))
    assert outcome == "unavailable"
    assert events[-1]["type"] == "error"


def test_a_repetition_loop_is_cut_and_the_answer_still_ends_cleanly() -> None:
    looping = ("Choose a gift. ",) + ("ينجم ",) * 400
    provider = Scripted("a", texts=looping)
    outcome, events = asyncio.run(run(provider))
    assert outcome == "done"
    assert text_of(events).count("ينجم") <= 5
    assert events[-1]["type"] == "done"


def test_normal_text_with_a_repeated_word_is_not_cut() -> None:
    texts = ("Very very good. ", "Yes yes, ", "the order is ready.")
    _, events = asyncio.run(run(Scripted("a", texts=texts)))
    assert text_of(events) == "".join(texts)


class SlowTools:
    """A provider whose tool round is longer than the first-token wait."""

    name = "slow"

    async def stream(
        self, request: Any, trace: Any = None, tools: Any = None
    ) -> AsyncGenerator[Any, None]:
        from nasj_ai.assistant_v1.tools import ToolsDone, ToolStatus

        yield ToolStatus("draw_gift_idea")
        await asyncio.sleep(0.15)  # the tool round: longer than the 0.1 s wait
        yield ToolsDone()
        await asyncio.sleep(0.02)  # the model's next round
        yield "Here it is."


def test_slow_tools_do_not_count_against_the_models_first_token_wait() -> None:
    """6 Dec live bug: a 15 s drawing plus the model's next round passed the 20 s wait."""
    fallback = Scripted("b", texts=("From fallback",))
    router = ModelRouter([Tier("primary", SlowTools(), 0.1), Tier("fallback", fallback, 1)])
    outcome, events = asyncio.run(run(router))
    assert outcome == "done"
    assert text_of(events) == "Here it is."
    assert events[-1]["provider"] == "primary"
    assert fallback.calls == 0
