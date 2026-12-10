import asyncio
import datetime
import json
import multiprocessing
from contextlib import aclosing
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.providers import OpenAICompatibleProvider, make_provider
from nasj_ai.assistant_v1.router import ModelRouter
from nasj_ai.assistant_v1.safeguards import BudgetExceededError, BudgetGuard, redact_sensitive_text
from nasj_ai.assistant_v1.schemas import ChatRequest
from nasj_ai.assistant_v1.worker import answer


def _make_request(**chat: Any) -> ChatRequest:
    return ChatRequest.model_validate(
        {
            "version": 1,
            "requestId": "11111111-1111-4111-8111-111111111111",
            "deadline": 9_999_999_999_999,
            "personas": ["BUYER_REPRESENTATIVE"],
            "chat": {
                "language": "en",
                "messages": [{"role": "user", "content": "Hello Nasouj"}],
                **chat,
            },
        }
    )


def _openai_settings(**overrides: Any) -> ChatSettings:
    payload: dict[str, Any] = {
        "amqp_url": "amqp://unused:unused@localhost/",
        "provider": "openai_compatible",
        "api_base_url": "https://integrate.api.nvidia.com/v1",
        "api_key": "nvapi-test-secret-key-1234567890",
        "model": "meta/llama-3.1-8b-instruct",
    }
    payload.update(overrides)
    return ChatSettings.model_validate(payload)


def _multiprocess_worker(state_file_str: str, results_queue: Any) -> None:
    guard = BudgetGuard(
        max_requests_per_minute=20,
        max_requests_per_day=3,
        max_daily_output_chars=10000,
        max_daily_spend_usd=1.0,
        input_cost_per_1m_tokens_usd=10.0,
        output_cost_per_1m_tokens_usd=10.0,
        state_path=Path(state_file_str),
        wall_clock=lambda: datetime.date(2026, 12, 4),
    )

    async def run() -> bool:
        try:
            res = await guard.reserve_request(prompt_bytes=5, max_output_tokens=5)
            await guard.reconcile_usage(
                res, output_chars=5, output_bytes=5, prompt_tokens=5, completion_tokens=5
            )
            return True
        except BudgetExceededError:
            return False

    results_queue.put(asyncio.run(run()))


def test_openai_compatible_settings_validation() -> None:
    s = _openai_settings()
    router = make_provider(s)
    assert isinstance(router, ModelRouter)
    assert isinstance(router.tiers[0].provider, OpenAICompatibleProvider)

    with pytest.raises(ValidationError):
        _openai_settings(api_base_url="http://integrate.api.nvidia.com/v1")
    with pytest.raises(ValidationError):
        _openai_settings(api_base_url="https://unapproved.example.test/v1")
    with pytest.raises(ValidationError):
        _openai_settings(api_key=None)
    with pytest.raises(ValidationError):
        _openai_settings(model="   ")


def test_redact_sensitive_text_strips_pii_and_tokens() -> None:
    raw = (
        "Contact me at artisan@example.tn or +216 22 345 678. "
        "My keys are sk-1234567890abcdef1234, nvapi-abcdef1234567890abcd, "
        "ghp_1234567890abcdef1234, and eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.sig12345678."
    )
    redacted = redact_sensitive_text(raw)
    assert "artisan@example.tn" not in redacted
    assert "+216 22 345 678" not in redacted
    assert "sk-1234567890abcdef1234" not in redacted
    assert "nvapi-abcdef1234567890abcd" not in redacted
    assert "ghp_1234567890abcdef1234" not in redacted
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "[REDACTED_EMAIL]" in redacted
    assert "[REDACTED_PHONE]" in redacted
    assert "[REDACTED_SECRET]" in redacted


def test_openai_compatible_provider_streams_redacts_and_records_usage() -> None:
    captured: dict[str, Any] = {}

    def respond(req: httpx.Request) -> httpx.Response:
        captured["auth"] = req.headers.get("authorization")
        captured["body"] = json.loads(req.content)
        sse = (
            b'data: {"choices":[{"delta":{"content":"Hello "},"finish_reason":null}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"from NASJ."},"finish_reason":"stop"}]}\n\n'
            b'data: {"choices":[],"usage":{"prompt_tokens":120,"completion_tokens":30}}\n\n'
            b"data: [DONE]\n\n"
        )
        return httpx.Response(200, content=sse)

    guard = BudgetGuard(
        max_requests_per_minute=10,
        max_requests_per_day=100,
        max_daily_output_chars=10000,
        max_daily_spend_usd=1.0,
        input_cost_per_1m_tokens_usd=1.0,
        output_cost_per_1m_tokens_usd=2.0,
    )
    provider = OpenAICompatibleProvider(
        _openai_settings(max_history_messages=2),
        transport=httpx.MockTransport(respond),
        budget_guard=guard,
    )
    req = _make_request(
        language="fr",
        messages=[
            {"role": "user", "content": "Old message 1"},
            {"role": "assistant", "content": "Old reply 1"},
            {
                "role": "user",
                "content": "My email is buyer@nasj.tn and phone +216 55 123 456",
            },
        ],
    )
    events: list[dict[str, Any]] = []

    async def send(event: dict[str, Any]) -> None:
        events.append(event)

    outcome = asyncio.run(answer(req, provider, send, 5.0))
    assert outcome == "done"
    assert captured["auth"] == "Bearer nvapi-test-secret-key-1234567890"
    assert captured["body"]["store"] is False
    assert captured["body"]["stream"] is True
    assert captured["body"]["stream_options"] == {"include_usage": True}
    assert len(captured["body"]["messages"]) == 3
    sent_user = captured["body"]["messages"][2]["content"]
    assert "buyer@nasj.tn" not in sent_user
    assert "+216 55 123 456" not in sent_user
    assert guard._day_prompt_tokens == 120
    assert guard._day_completion_tokens == 30
    assert guard._day_spend_usd == pytest.approx((120 * 1.0 + 30 * 2.0) / 1_000_000.0)
    assert "".join(e.get("text", "") for e in events if e["type"] == "delta") == "Hello from NASJ."
    assert events[-1]["type"] == "done"


async def _collect(provider: OpenAICompatibleProvider, req: ChatRequest) -> list[str]:
    return [c async for c in provider.stream(req) if isinstance(c, str)]


def test_missing_or_invalid_usage_metadata_falls_back_conservatively() -> None:
    def respond(_: httpx.Request) -> httpx.Response:
        sse = (
            b'data: {"choices":[{"delta":{"content":"123456"},"finish_reason":"stop"}]}\n\n'
            b'data: {"choices":[],"usage":{"prompt_tokens":-5,"completion_tokens":"bad"}}\n\n'
            b"data: [DONE]\n\n"
        )
        return httpx.Response(200, content=sse)

    guard = BudgetGuard(
        max_requests_per_minute=10,
        max_requests_per_day=100,
        max_daily_output_chars=10000,
        max_daily_spend_usd=1.0,
        input_cost_per_1m_tokens_usd=1.0,
        output_cost_per_1m_tokens_usd=2.0,
    )
    provider = OpenAICompatibleProvider(
        _openai_settings(),
        transport=httpx.MockTransport(respond),
        budget_guard=guard,
    )
    chunks = asyncio.run(_collect(provider, _make_request()))
    assert chunks == ["123456"]
    assert guard._day_prompt_tokens > 0
    assert guard._day_completion_tokens == 6
    assert guard._day_spend_usd > 0


def test_partial_stream_cancellation_and_failure_bill_partial_usage() -> None:
    def respond(_: httpx.Request) -> httpx.Response:
        sse = (
            b'data: {"choices":[{"delta":{"content":"abcdef"},"finish_reason":null}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"ghijkl"},"finish_reason":"stop"}]}\n\n'
            b"data: [DONE]\n\n"
        )
        return httpx.Response(200, content=sse)

    guard = BudgetGuard(
        max_requests_per_minute=10,
        max_requests_per_day=100,
        max_daily_output_chars=10000,
    )
    provider = OpenAICompatibleProvider(
        _openai_settings(),
        transport=httpx.MockTransport(respond),
        budget_guard=guard,
    )

    async def cancel_after_first() -> str:
        async with aclosing(provider.stream(_make_request())) as stream:
            async for chunk in stream:
                if isinstance(chunk, str):
                    return chunk
        return ""

    first = asyncio.run(cancel_after_first())
    assert first == "abcdef"
    assert guard._day_chars == 6
    assert guard._day_completion_tokens == 6
    assert guard._reserved_requests == 0
    assert guard._reserved_spend_usd == 0.0


@pytest.mark.parametrize(
    "mode",
    ["http_503", "timeout", "truncated", "tool_calls", "malformed", "non_sse"],
)
def test_openai_compatible_failures_map_safely(mode: str) -> None:
    def respond(req: httpx.Request) -> httpx.Response:
        if mode == "timeout":
            raise httpx.ReadTimeout("secret-endpoint-timeout", request=req)
        if mode == "http_503":
            return httpx.Response(503, content=b"upstream error")
        bodies = {
            "truncated": b'data: {"choices":[{"delta":{"content":"hi"}}]}\n',
            "tool_calls": b'data: {"choices":[{"delta":{"tool_calls":[{}]}}]}\n\ndata: [DONE]\n',
            "malformed": b"data: {not-json}\n",
            "non_sse": b'{"choices":[]}\n',
        }
        return httpx.Response(200, content=bodies[mode])

    provider = OpenAICompatibleProvider(_openai_settings(), transport=httpx.MockTransport(respond))
    events: list[dict[str, Any]] = []

    async def send(event: dict[str, Any]) -> None:
        events.append(event)

    outcome = asyncio.run(answer(_make_request(), provider, send, 5.0))
    assert outcome == "unavailable"
    assert events[-1]["type"] == "error"
    assert events[-1]["code"] == "ASSISTANT_UNAVAILABLE"
    assert "secret-endpoint-timeout" not in json.dumps(events)


def test_budget_guard_persists_across_restart_and_enforces_spend(tmp_path: Path) -> None:
    state_file = tmp_path / "quota.json"
    today = datetime.date(2026, 12, 4)

    guard1 = BudgetGuard(
        max_requests_per_minute=10,
        max_requests_per_day=5,
        max_daily_output_chars=10000,
        max_daily_spend_usd=0.006,
        input_cost_per_1m_tokens_usd=500.0,
        output_cost_per_1m_tokens_usd=500.0,
        state_path=state_file,
        wall_clock=lambda: today,
    )

    async def step1() -> None:
        res = await guard1.reserve_request(prompt_bytes=10, max_output_tokens=1)
        await guard1.reconcile_usage(
            res, output_chars=10, output_bytes=10, prompt_tokens=2, completion_tokens=2
        )

    asyncio.run(step1())
    assert state_file.exists()

    guard2 = BudgetGuard(
        max_requests_per_minute=10,
        max_requests_per_day=5,
        max_daily_output_chars=10000,
        max_daily_spend_usd=0.006,
        input_cost_per_1m_tokens_usd=500.0,
        output_cost_per_1m_tokens_usd=500.0,
        state_path=state_file,
        wall_clock=lambda: today,
    )

    async def step2() -> None:
        with pytest.raises(BudgetExceededError):
            await guard2.reserve_request(prompt_bytes=10, max_output_tokens=1)

    asyncio.run(step2())


def test_budget_guard_corrupt_state_fails_closed_and_quarantines(tmp_path: Path) -> None:
    state_file = tmp_path / "quota.json"
    state_file.write_text("{corrupt-json", encoding="utf-8")
    guard = BudgetGuard(
        max_requests_per_minute=10,
        max_requests_per_day=10,
        max_daily_output_chars=1000,
        state_path=state_file,
    )

    async def run() -> None:
        with pytest.raises(BudgetExceededError, match="quota_state_corrupted"):
            await guard.reserve_request(prompt_bytes=10, max_output_tokens=10)

    asyncio.run(run())
    assert not state_file.exists()
    assert list(tmp_path.glob("quota.corrupt.*"))


def test_budget_guard_midnight_rollover_with_inflight_reservation(tmp_path: Path) -> None:
    state_file = tmp_path / "quota.json"
    day = [datetime.date(2026, 12, 4)]
    guard = BudgetGuard(
        max_requests_per_minute=10,
        max_requests_per_day=2,
        max_daily_output_chars=1000,
        state_path=state_file,
        wall_clock=lambda: day[0],
    )

    async def run() -> None:
        res = await guard.reserve_request(prompt_bytes=10, max_output_tokens=10)
        day[0] = datetime.date(2026, 12, 5)
        await guard.reconcile_usage(
            res, output_chars=4, output_bytes=4, prompt_tokens=3, completion_tokens=1
        )
        assert guard._current_day == "2026-12-05"
        assert guard._day_requests == 1
        assert guard._reserved_requests == 0

    asyncio.run(run())


def test_budget_guard_is_concurrency_safe_and_prevents_overspend() -> None:
    guard = BudgetGuard(
        max_requests_per_minute=10,
        max_requests_per_day=10,
        max_daily_output_chars=10000,
        max_daily_spend_usd=0.0025,
        input_cost_per_1m_tokens_usd=100.0,
        output_cost_per_1m_tokens_usd=100.0,
    )

    async def attempt() -> bool:
        try:
            await guard.reserve_request(prompt_bytes=5, max_output_tokens=5)
            return True
        except BudgetExceededError:
            return False

    async def run_burst() -> list[bool]:
        return await asyncio.gather(*(attempt() for _ in range(8)))

    results = asyncio.run(run_burst())
    assert sum(1 for r in results if r) == 2


def test_budget_guard_multiprocess_flock_enforces_daily_limit(tmp_path: Path) -> None:
    state_file = tmp_path / "quota.json"
    ctx = multiprocessing.get_context("spawn")
    q = ctx.Queue()
    procs = [ctx.Process(target=_multiprocess_worker, args=(str(state_file), q)) for _ in range(5)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=15)
        assert p.exitcode == 0
    outcomes = [q.get(timeout=5) for _ in range(5)]
    assert sum(1 for ok in outcomes if ok) == 3
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert saved["requests"] == 3
