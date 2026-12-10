"""Read tools: MCP client, the provider's tool loop, router and worker behaviour."""

import asyncio
import json
import time
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any, get_args
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.profiles import load_profiles
from nasj_ai.assistant_v1.prompt import build_system_prompt
from nasj_ai.assistant_v1.providers import OpenAICompatibleProvider, ProviderError
from nasj_ai.assistant_v1.router import ModelRouter, Tier
from nasj_ai.assistant_v1.schemas import ChatRequest, ToolName
from nasj_ai.assistant_v1.tools import KNOWN_TOOLS, ToolsDone, ToolSession, ToolStatus
from nasj_ai.assistant_v1.worker import answer, tool_session_for

MCP = "http://127.0.0.1:3001/internal/mcp"
TOKEN = "header.payload.signature-for-tests-only"
FIXTURE = Path(__file__).parents[1] / "fixtures" / "assistant_v1_events.json"
CONTRACT = Path(__file__).parents[3] / "website" / "packages" / "contracts" / "src" / "assistant.ts"


def request(
    token: str | None = TOKEN, personas: tuple[str, ...] = ("BUYER_REPRESENTATIVE",)
) -> ChatRequest:
    return ChatRequest.model_validate(
        {
            "version": 1,
            "requestId": str(uuid4()),
            "deadline": int(time.time() * 1000) + 60000,
            "personas": list(personas),
            "chat": {"language": "en", "messages": [{"role": "user", "content": "My orders?"}]},
            **({"toolToken": token} if token else {}),
        }
    )


def settings(**overrides: Any) -> ChatSettings:
    payload: dict[str, Any] = {
        "amqp_url": "amqp://unused:unused@localhost/",
        "provider": "openai_compatible",
        "api_key": "nvapi-test-secret-key-1234567890",
        "model": "primary-model",
        "fallback_model": "fallback-model",
        "tools_url": MCP,
    }
    payload.update(overrides)
    return ChatSettings.model_validate(payload)


TOOL_LIST = [
    {
        "name": "list_my_orders",
        "description": "List orders",
        "inputSchema": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {"status": {"type": "string"}},
        },
    },
    {"name": "get_my_cart", "description": "Cart", "inputSchema": {"type": "object"}},
    {"name": "delete_everything", "description": "Not ours", "inputSchema": {"type": "object"}},
]


class FakeMcp:
    """The website's endpoint: answers tools/list and tools/call, records what it got."""

    def __init__(self, sse: bool = True, status: int = 200) -> None:
        self.sse = sse
        self.status = status
        self.calls: list[dict[str, Any]] = []
        self.auth: list[str] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        self.auth.append(req.headers.get("authorization", ""))
        self.calls.append(body)
        if self.status != 200:
            return httpx.Response(self.status, json={"code": "UNAUTHORIZED"})
        if body["method"] == "tools/list":
            result: dict[str, Any] = {"tools": TOOL_LIST}
        else:
            data = {"count": 1, "orders": [{"code": "NSJ-1008", "status": "WORKING"}]}
            result = {"content": [{"type": "text", "text": json.dumps(data)}]}
        message = {"jsonrpc": "2.0", "id": body["id"], "result": result}
        if self.sse:
            text = f"event: message\ndata: {json.dumps(message)}\n\n"
            return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})
        return httpx.Response(200, json=message)


def session(mcp: FakeMcp, allowed: tuple[str, ...] = ("list_my_orders",), **kw: Any) -> ToolSession:
    return ToolSession(MCP, SecretStr(TOKEN), allowed, transport=httpx.MockTransport(mcp), **kw)


# --- ToolSession -------------------------------------------------------------------------


@pytest.mark.parametrize("sse", [True, False])
def test_specs_keep_only_allowed_known_tools_in_openai_format(sse: bool) -> None:
    mcp = FakeMcp(sse=sse)
    specs = asyncio.run(session(mcp).specs())
    assert [s["function"]["name"] for s in specs] == ["list_my_orders"]
    assert "$schema" not in specs[0]["function"]["parameters"]
    assert mcp.auth == [f"Bearer {TOKEN}"]


def test_specs_are_fetched_once_and_a_refusal_means_no_tools() -> None:
    mcp = FakeMcp()
    tools = session(mcp)
    asyncio.run(tools.specs())
    asyncio.run(tools.specs())
    assert len(mcp.calls) == 1
    assert asyncio.run(session(FakeMcp(status=401)).specs()) == []


def test_calls_are_bounded_and_validated() -> None:
    mcp = FakeMcp()
    tools = session(mcp, max_calls=1)
    asyncio.run(tools.specs())
    assert json.loads(asyncio.run(tools.call("get_my_cart", "{}"))) == {"error": "UNKNOWN_TOOL"}
    assert json.loads(asyncio.run(tools.call("list_my_orders", "[1]"))) == {
        "error": "INVALID_INPUT"
    }
    assert not tools.can_call()
    assert json.loads(asyncio.run(tools.call("list_my_orders", "{}"))) == {
        "error": "TOO_MANY_CALLS"
    }
    assert [c["method"] for c in mcp.calls] == ["tools/list"]  # nothing invalid was sent


def test_a_mismatched_or_broken_response_is_a_safe_error() -> None:
    def respond(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        if body["method"] == "tools/list":
            return FakeMcp(sse=False)(req)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": "other", "result": {}})

    tools = ToolSession(
        MCP, SecretStr(TOKEN), ["list_my_orders"], transport=httpx.MockTransport(respond)
    )
    asyncio.run(tools.specs())
    assert json.loads(asyncio.run(tools.call("list_my_orders", "{}"))) == {"error": "UNAVAILABLE"}


def test_tool_token_never_leaks_into_dumps_or_repr() -> None:
    req = request()
    assert TOKEN not in repr(req)
    assert TOKEN not in req.model_dump_json()
    with pytest.raises(ValidationError):
        request(token="short")


def test_session_only_with_token_url_and_profile_tools() -> None:
    assert tool_session_for(settings(), request()) is not None
    assert tool_session_for(settings(), request(token=None)) is None
    assert tool_session_for(settings(tools_url=""), request()) is None
    guest = tool_session_for(settings(), request(personas=()))
    assert guest is not None and guest.allowed == {"search_products", "list_my_notifications"}


def test_tools_url_must_be_the_internal_endpoint() -> None:
    with pytest.raises(ValidationError):
        settings(tools_url="http://127.0.0.1:3001/api/v1/market/orders")
    with pytest.raises(ValidationError):
        settings(tools_url="http://user:pw@127.0.0.1:3001/internal/mcp")


def test_profile_tools_and_contract_names_match_the_website() -> None:
    names = set(get_args(ToolName))
    assert names == KNOWN_TOOLS
    for profile in load_profiles().values():
        assert set(profile.config.tools) <= names
    if CONTRACT.exists():  # same list as assistantToolNames in the website contract
        source = CONTRACT.read_text(encoding="utf-8")
        block = source.split("assistantToolNames = [", 1)[1].split("]", 1)[0]
        assert {n.strip().strip("',") for n in block.split() if n.strip()} == names


# --- Provider tool loop ------------------------------------------------------------------


def sse_text(*texts: str) -> bytes:
    lines = [
        json.dumps({"choices": [{"delta": {"content": t}, "finish_reason": None}]}) for t in texts
    ]
    return b"".join(f"data: {x}\n\n".encode() for x in lines) + b"data: [DONE]\n\n"


def sse_tool_call(name: str, args: str, preamble: str = "") -> bytes:
    chunks: list[dict[str, Any]] = []
    if preamble:
        chunks.append({"choices": [{"delta": {"content": preamble}, "finish_reason": None}]})
    call = {"index": 0, "id": "call-1", "type": "function", "function": {"name": name}}
    chunks.append({"choices": [{"delta": {"tool_calls": [call]}, "finish_reason": None}]})
    more = {"index": 0, "function": {"arguments": args}}
    chunks.append({"choices": [{"delta": {"tool_calls": [more]}, "finish_reason": "tool_calls"}]})
    return b"".join(f"data: {json.dumps(c)}\n\n".encode() for c in chunks) + b"data: [DONE]\n\n"


class FakeNvidia:
    def __init__(self, *replies: bytes, status: int = 200) -> None:
        self.replies = list(replies)
        self.bodies: list[dict[str, Any]] = []
        self.status = status

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(req.content))
        if self.status != 200:
            return httpx.Response(self.status, content=b"overloaded")
        return httpx.Response(200, content=self.replies.pop(0))


async def collect(stream: AsyncGenerator[Any, None]) -> list[Any]:
    return [item async for item in stream]


def provider(nvidia: FakeNvidia, **overrides: Any) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(settings(**overrides), transport=httpx.MockTransport(nvidia))


def test_tool_round_then_answer_drops_the_preamble() -> None:
    nvidia = FakeNvidia(
        sse_tool_call("list_my_orders", '{"status":"open"}', preamble="Let me check. "),
        sse_text("Your order NSJ-1008 ", "is being made."),
    )
    mcp = FakeMcp()
    trace: dict[str, str] = {}
    items = asyncio.run(collect(provider(nvidia).stream(request(), trace, session(mcp))))
    assert items == [
        ToolStatus("list_my_orders"),
        ToolsDone(),
        "Your order NSJ-1008 is being made.",
    ]
    first, second = nvidia.bodies
    assert first["tool_choice"] == "auto"
    assert first["tools"][0]["function"]["name"] == "list_my_orders"
    assert "read this user's own NASJ data" in first["messages"][0]["content"]
    tool_turn = second["messages"][-2:]
    assert tool_turn[0]["tool_calls"][0]["function"] == {
        "name": "list_my_orders",
        "arguments": '{"status":"open"}',
    }
    assert tool_turn[0]["content"] == ""  # the "Let me check." preamble is not kept
    assert tool_turn[1] == {
        "role": "tool",
        "tool_call_id": "call-1",
        "content": json.dumps({"count": 1, "orders": [{"code": "NSJ-1008", "status": "WORKING"}]})
        + "\n\n[Reply language: English.]",
    }
    assert mcp.calls[-1]["params"] == {"name": "list_my_orders", "arguments": {"status": "open"}}
    assert trace["tools"] == "list_my_orders,"


def test_after_the_call_budget_the_model_must_answer_in_text() -> None:
    nvidia = FakeNvidia(sse_tool_call("list_my_orders", "{}"), sse_text("Done."))
    items = asyncio.run(
        collect(provider(nvidia).stream(request(), None, session(FakeMcp(), max_calls=1)))
    )
    assert items[-1] == "Done."
    assert nvidia.bodies[1]["tool_choice"] == "none"


def test_without_tools_a_tool_call_is_still_rejected_and_no_tools_are_sent() -> None:
    nvidia = FakeNvidia(sse_tool_call("list_my_orders", "{}"))
    with pytest.raises(ProviderError):
        asyncio.run(collect(provider(nvidia).stream(request(token=None))))
    assert "tools" not in nvidia.bodies[0]
    assert "cannot see this user's orders" in nvidia.bodies[0]["messages"][0]["content"]


def test_a_long_text_start_is_streamed_even_with_tools_offered() -> None:
    long = "x" * 150
    nvidia = FakeNvidia(sse_text(long, " end"))
    items = asyncio.run(collect(provider(nvidia).stream(request(), None, session(FakeMcp()))))
    assert "".join(items) == long + " end"
    assert items[0] == long  # released as soon as it passed the hold limit


def test_prompt_section_follows_tool_availability() -> None:
    on = build_system_prompt(request(), tools_on=True)
    off = build_system_prompt(request(), tools_on=False)
    assert "read this user's own NASJ data" in on
    assert "cannot see this user's orders" not in on and "cannot see your orders" not in on
    assert "cannot see this user's orders" in off


# --- Router and worker -------------------------------------------------------------------


class Scripted:
    name = "scripted"

    def __init__(self, items: list[Any], fail_at: int | None = None) -> None:
        self.items = items
        self.fail_at = fail_at

    async def stream(
        self, req: ChatRequest, trace: dict[str, str] | None = None, tools: object = None
    ) -> AsyncGenerator[Any, None]:
        for index, item in enumerate(self.items):
            if index == self.fail_at:
                raise ProviderError()
            yield item


async def run(prov: Any, tools: ToolSession | None) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []

    async def send(event: dict[str, Any]) -> None:
        events.append(event)

    await answer(request(), prov, send, 10.0, tools)
    return events


def test_status_then_text_reaches_the_website_in_order() -> None:
    prov = Scripted([ToolStatus("get_order"), "NSJ-1008 is being made."])
    events = asyncio.run(run(prov, session(FakeMcp())))
    assert [e["type"] for e in events] == ["status", "delta", "done"]
    assert events[0] == {**events[0], "stage": "tool", "tool": "get_order"}
    assert [e["seq"] for e in events] == [0, 1, 2]


def test_no_status_event_without_a_tool_session() -> None:
    events = asyncio.run(run(Scripted([ToolStatus("get_order"), "Hi"]), None))
    assert [e["type"] for e in events] == ["delta", "done"]


def test_primary_failing_after_a_tool_status_falls_back() -> None:
    primary = Scripted([ToolStatus("list_my_orders"), "never"], fail_at=1)
    fallback = Scripted(["From fallback"])
    router = ModelRouter([Tier("primary", primary, 1), Tier("fallback", fallback, 1)])
    events = asyncio.run(run(router, session(FakeMcp())))
    assert [e["type"] for e in events] == ["status", "delta", "done"]
    assert events[-1]["provider"] == "fallback"


def test_only_tool_status_and_no_text_is_an_error() -> None:
    events = asyncio.run(run(Scripted([ToolStatus("get_order")]), session(FakeMcp())))
    assert [e["type"] for e in events] == ["status", "error"]


def test_contract_fixture_has_a_status_event_for_every_tool() -> None:
    events = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert {e["tool"] for e in events if e.get("stage") == "tool"} == KNOWN_TOOLS
