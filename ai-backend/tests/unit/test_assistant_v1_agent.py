"""Agent mode: propose_* results become `action` events, never text the model can repeat."""

import asyncio
import json
from typing import Any

import httpx
from pydantic import SecretStr
from test_assistant_v1_tools import (
    MCP,
    TOKEN,
    FakeNvidia,
    Scripted,
    collect,
    provider,
    request,
    run,
    sse_text,
    sse_tool_call,
)

from nasj_ai.assistant_v1.prompt import build_system_prompt
from nasj_ai.assistant_v1.tools import (
    MAX_ACTIONS,
    ToolAction,
    ToolsDone,
    ToolSession,
    ToolStatus,
)

CANCEL = {
    "kind": "cancel_order",
    "orderId": "id-NSJ-3",
    "code": "NSJ-3",
    "title": "Mugs",
    "reason": "Event moved",
}
PROPOSALS = ("propose_cart_quantity", "propose_cancel_order", "propose_custom_request")


class FakeAgentMcp:
    """The website: lists the proposal tools and answers like assistant-tools.ts does."""

    def __init__(self, result: dict[str, Any] | str) -> None:
        self.result = result

    def __call__(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        if body["method"] == "tools/list":
            tools = [
                {"name": n, "description": n, "inputSchema": {"type": "object"}} for n in PROPOSALS
            ]
            result: dict[str, Any] = {"tools": tools}
        else:
            text = self.result if isinstance(self.result, str) else json.dumps(self.result)
            result = {"content": [{"type": "text", "text": text}]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": result})


def agent_session(result: dict[str, Any] | str) -> ToolSession:
    tools = ToolSession(
        MCP,
        SecretStr(TOKEN),
        PROPOSALS,
        transport=httpx.MockTransport(FakeAgentMcp(result)),
        max_calls=8,
    )
    asyncio.run(tools.specs())
    return tools


def call(tools: ToolSession, name: str = "propose_cancel_order") -> Any:
    return json.loads(asyncio.run(tools.call(name, '{"order":"NSJ-3","reason":"Event moved"}')))


def test_the_action_goes_to_the_widget_and_the_model_only_reads_the_rest() -> None:
    tools = agent_session(
        {"proposed": True, "waitingForBuyer": True, "code": "NSJ-3", "action": CANCEL}
    )
    assert call(tools) == {"proposed": True, "waitingForBuyer": True, "code": "NSJ-3"}
    assert tools.take_actions() == [ToolAction(CANCEL)]
    assert tools.take_actions() == []


def test_a_refusal_has_no_action_and_reaches_the_model_unchanged() -> None:
    tools = agent_session({"proposed": False, "reason": "NOT_CANCELLABLE", "code": "NSJ-1"})
    assert call(tools) == {"proposed": False, "reason": "NOT_CANCELLABLE", "code": "NSJ-1"}
    assert tools.take_actions() == []
    assert call(agent_session("not json")) == {"error": "UNAVAILABLE"}


def test_at_most_three_proposals_per_answer() -> None:
    tools = agent_session({"proposed": True, "action": CANCEL})
    for number in range(MAX_ACTIONS + 1):
        action = {**CANCEL, "code": f"NSJ-{number}"}
        tools.transport = httpx.MockTransport(FakeAgentMcp({"proposed": True, "action": action}))
        expected: dict[str, bool | str] = (
            {"proposed": True} if number < MAX_ACTIONS else {"error": "TOO_MANY_PROPOSALS"}
        )
        assert call(tools) == expected
    assert len(tools.take_actions()) == MAX_ACTIONS


def test_the_same_card_is_shown_once_even_after_a_fallback() -> None:
    tools = agent_session({"proposed": True, "action": CANCEL})
    assert call(tools) == {"proposed": True}
    tools.next_tier()  # the fallback model proposes the same thing again
    assert call(tools) == {"proposed": True}
    assert tools.take_actions() == [ToolAction(CANCEL)]


def test_a_fallback_model_gets_its_own_tool_calls() -> None:
    tools = agent_session({"proposed": True, "action": CANCEL})
    tools.max_calls = 1
    call(tools)
    assert not tools.can_call()
    tools.next_tier()
    assert tools.can_call()


def test_the_provider_yields_the_action_and_the_model_never_sees_it() -> None:
    nvidia = FakeNvidia(
        sse_tool_call("propose_cancel_order", '{"order":"NSJ-3","reason":"Event moved"}'),
        sse_text("The card is ready: press Confirm to cancel NSJ-3."),
    )
    tools = agent_session({"proposed": True, "code": "NSJ-3", "action": CANCEL})
    items = asyncio.run(collect(provider(nvidia).stream(request(), None, tools)))
    assert items == [
        ToolStatus("propose_cancel_order"),
        ToolAction(CANCEL),
        ToolsDone(),
        "The card is ready: press Confirm to cancel NSJ-3.",
    ]
    second = json.dumps(nvidia.bodies[1]["messages"])
    assert "id-NSJ-3" not in second  # the action payload is not in the model's context
    assert "Proposing actions" in nvidia.bodies[0]["messages"][0]["content"]


def test_the_worker_sends_the_action_event_in_order() -> None:
    prov = Scripted([ToolStatus("propose_cancel_order"), ToolAction(CANCEL), "Press Confirm."])
    events = asyncio.run(run(prov, agent_session({})))
    assert [e["type"] for e in events] == ["status", "action", "delta", "done"]
    assert events[1]["action"] == CANCEL
    events = asyncio.run(run(Scripted([ToolAction(CANCEL), "Hi"]), None))
    assert [e["type"] for e in events] == ["delta", "done"]


def test_the_agent_rules_follow_the_tools_the_website_really_offered() -> None:
    with_agent = build_system_prompt(request(), tools_on=True, offered=frozenset(PROPOSALS))
    assert "Proposing actions" in with_agent and "Never say it is done" in with_agent
    # Agent mode off on the website: the profile allows the tools, but they were not offered.
    reads_only = frozenset({"search_products", "get_order", "draw_gift_idea"})
    assert "Proposing actions" not in build_system_prompt(
        request(), tools_on=True, offered=reads_only
    )
    # Associations prepare order steps too.
    coordinator = request(personas=("ASSOCIATION_COORDINATOR",))
    assert "Proposing actions" in build_system_prompt(coordinator, tools_on=True)
    # A woman artisan gets her own short rules, never the cart and price ones.
    artisane = request(personas=("ARTISAN",))
    with_her_agent = build_system_prompt(artisane, tools_on=True)
    assert "propose_my_work_step" in with_her_agent and "propose_checkout" not in with_her_agent
    # Agent mode off on the website: she only reads her work.
    assert "Proposing actions" not in build_system_prompt(
        artisane, tools_on=True, offered=frozenset({"get_my_artisane_work"})
    )
