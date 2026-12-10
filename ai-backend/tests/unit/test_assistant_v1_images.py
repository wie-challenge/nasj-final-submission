"""Gift idea images: safety check, drawing, the draw_gift_idea tool and the `image` event."""

import asyncio
import base64
import datetime
import json
from typing import Any

import httpx
import pytest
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
    settings,
    sse_text,
    sse_tool_call,
)

from nasj_ai.assistant_v1.images import (
    STYLE,
    DailyImageBudget,
    DrawError,
    GiftArtist,
    clean_description,
    is_safe,
)
from nasj_ai.assistant_v1.prompt import build_system_prompt
from nasj_ai.assistant_v1.tools import ToolImage, ToolsDone, ToolSession, ToolStatus, drawn

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
IDEA_ID = "cmidea0000000000000000001"


class FakeNvidiaImages:
    """The safety model (chat completions) and the FLUX endpoint, recording what they got."""

    def __init__(
        self,
        verdict: str = '{"User Safety": "safe"} ',
        safety_status: int = 200,
        image: bytes = JPEG,
        finish: str = "SUCCESS",
        image_status: int = 200,
    ) -> None:
        self.verdict = verdict
        self.safety_status = safety_status
        self.image = image
        self.finish = finish
        self.image_status = image_status
        self.safety: list[dict[str, Any]] = []
        self.paint: list[dict[str, Any]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        assert req.headers["authorization"] == "Bearer nvapi-test-secret-key-1234567890"
        if req.url.path.endswith("/chat/completions"):
            self.safety.append(body)
            content = {"choices": [{"message": {"content": self.verdict}}]}
            return httpx.Response(self.safety_status, json=content)
        assert str(req.url) == settings().image_url
        self.paint.append(body)
        artifact = {"base64": base64.b64encode(self.image).decode(), "finishReason": self.finish}
        return httpx.Response(self.image_status, json={"artifacts": [artifact]})


def artist(nvidia: FakeNvidiaImages, **overrides: Any) -> GiftArtist:
    return GiftArtist(settings(**overrides), transport=httpx.MockTransport(nvidia))


def draw(a: GiftArtist, description: object) -> bytes:
    return asyncio.run(a.draw(description))


# --- Checks before drawing -----------------------------------------------------------------


def test_only_an_exact_safe_verdict_counts_as_safe() -> None:
    assert is_safe('{"User Safety": "safe"} ')
    assert not is_safe('{"User Safety": "unsafe", "Safety Categories": "Sexual"}')
    for answer in ["safe", "", "{}", '["safe"]', '{"User Safety": "Safe"}', "not json"]:
        assert not is_safe(answer)


def test_descriptions_are_one_short_line_without_personal_data() -> None:
    assert clean_description("  blue\n Nabeul   cups ") == "blue Nabeul cups"
    cleaned = clean_description("cups for Sami, call +216 20 123 456 or sami@example.tn")
    assert "20 123 456" not in cleaned and "sami@example.tn" not in cleaned
    for bad in ["", "ab", "x" * 301, None, 12, ["cups"]]:
        with pytest.raises(DrawError) as error:
            clean_description(bad)
        assert error.value.code == "INVALID_INPUT"


# --- Drawing ---------------------------------------------------------------------------------


def test_a_safe_description_is_drawn_with_the_fixed_style() -> None:
    nvidia = FakeNvidiaImages()
    assert draw(artist(nvidia), "Blue and white Nabeul ceramic coffee cups") == JPEG
    assert nvidia.safety[0]["model"] == "nvidia/llama-3.1-nemotron-safety-guard-8b-v3"
    assert nvidia.safety[0]["messages"] == [
        {"role": "user", "content": "Blue and white Nabeul ceramic coffee cups"}
    ]
    # The endpoint refuses a seed and more than 4 steps (tested live, 6 Dec 2026).
    assert nvidia.paint == [
        {
            "prompt": f"Blue and white Nabeul ceramic coffee cups. {STYLE}",
            "width": 1024,
            "height": 1024,
            "steps": 4,
        }
    ]
    assert "no people" in STYLE and "no logos" in STYLE and "no text" in STYLE


@pytest.mark.parametrize(
    ("fake", "code"),
    [
        (FakeNvidiaImages(verdict='{"User Safety": "unsafe"}'), "UNSAFE"),
        (FakeNvidiaImages(verdict="I cannot tell"), "UNSAFE"),
        # Fails closed: no verdict, no drawing.
        (FakeNvidiaImages(safety_status=503), "UNAVAILABLE"),
    ],
)
def test_nothing_is_drawn_without_a_safe_verdict(fake: FakeNvidiaImages, code: str) -> None:
    with pytest.raises(DrawError) as error:
        draw(artist(fake), "a gift")
    assert error.value.code == code
    assert fake.paint == []


@pytest.mark.parametrize(
    ("fake", "code"),
    [
        (FakeNvidiaImages(finish="CONTENT_FILTERED"), "UNSAFE"),
        (FakeNvidiaImages(image=b"<svg/>"), "UNAVAILABLE"),
        (FakeNvidiaImages(image=JPEG + b"\x00" * (2 * 1024 * 1024)), "UNAVAILABLE"),
        (FakeNvidiaImages(image_status=422), "UNAVAILABLE"),
    ],
)
def test_a_filtered_broken_or_oversized_image_is_refused(fake: FakeNvidiaImages, code: str) -> None:
    with pytest.raises(DrawError) as error:
        draw(artist(fake), "a gift")
    assert error.value.code == code


def test_drawing_needs_the_external_provider_and_settings() -> None:
    nvidia = FakeNvidiaImages()
    for overrides in [{"image_url": ""}, {"image_safety_model": " "}]:
        with pytest.raises(DrawError) as error:
            draw(artist(nvidia, **overrides), "a gift")
        assert error.value.code == "UNAVAILABLE"
    assert nvidia.safety == [] and nvidia.paint == []
    with pytest.raises(ValueError, match="ai.api.nvidia.com"):
        settings(image_url="https://evil.example/v1/genai/x")
    with pytest.raises(ValueError, match="ai.api.nvidia.com"):
        settings(image_url="http://ai.api.nvidia.com/v1/genai/x")


def test_the_daily_image_budget_caps_the_worker_and_resets_each_day() -> None:
    day = [datetime.date(2026, 12, 6)]
    budget = DailyImageBudget(2, today=lambda: day[0])
    assert budget.spend() and budget.spend() and not budget.spend()
    day[0] = datetime.date(2026, 12, 7)
    assert budget.spend()
    nvidia = FakeNvidiaImages()
    capped = artist(nvidia, max_daily_images=1)
    draw(capped, "a gift")
    with pytest.raises(DrawError) as error:
        draw(capped, "another gift")
    assert error.value.code == "BUSY"
    assert len(nvidia.paint) == 1


# --- The draw_gift_idea tool -----------------------------------------------------------------


class FakeWebsite:
    """tools/list on /internal/mcp and the image store on /internal/gift-ideas."""

    def __init__(self, status: int = 201, body: dict[str, Any] | None = None) -> None:
        self.status = status
        self.body = body if body is not None else {"id": IDEA_ID}
        self.saved: list[bytes] = []
        self.auth: list[str] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        if req.url.path == "/internal/gift-ideas":
            self.auth.append(req.headers["authorization"])
            self.saved.append(base64.b64decode(body["base64"]))
            return httpx.Response(self.status, json=self.body)
        assert req.url.path == "/internal/mcp" and body["method"] == "tools/list"
        tool = {
            "name": "draw_gift_idea",
            "description": "Draw a gift idea",
            "inputSchema": {"type": "object", "properties": {"description": {"type": "string"}}},
        }
        message = {"jsonrpc": "2.0", "id": body["id"], "result": {"tools": [tool]}}
        return httpx.Response(200, json=message)


def gift_session(website: FakeWebsite, nvidia: FakeNvidiaImages | None = None) -> ToolSession:
    tools = ToolSession(
        MCP,
        SecretStr(TOKEN),
        ("draw_gift_idea",),
        transport=httpx.MockTransport(website),
        artist=artist(nvidia) if nvidia else None,
    )
    asyncio.run(tools.specs())
    return tools


def call(tools: ToolSession, arguments: str = '{"description":"blue Nabeul cups"}') -> Any:
    return json.loads(asyncio.run(tools.call("draw_gift_idea", arguments)))


def test_the_tool_draws_saves_for_the_buyer_and_reports_the_image_once() -> None:
    website, nvidia = FakeWebsite(), FakeNvidiaImages()
    tools = gift_session(website, nvidia)
    result = call(tools)
    assert result == json.loads(drawn(IDEA_ID))
    # The model gets the id, so it can propose a custom request with this picture as its photo.
    assert result["ideaId"] == IDEA_ID and "propose_custom_request" in result["note"]
    assert website.saved == [JPEG]
    assert website.auth == [f"Bearer {TOKEN}"]
    assert tools.take_images() == [ToolImage(IDEA_ID)]
    assert tools.take_images() == []
    # One drawing per message, even if the model asks again.
    assert call(tools) == {"error": "ONE_PER_MESSAGE"}
    assert len(nvidia.paint) == 1


@pytest.mark.parametrize(
    ("website", "code"),
    [
        (FakeWebsite(429, {"code": "DAILY_LIMIT"}), "DAILY_LIMIT"),
        (FakeWebsite(403, {"code": "FORBIDDEN"}), "UNAVAILABLE"),
        (FakeWebsite(201, {"id": "../../etc/passwd"}), "UNAVAILABLE"),
    ],
)
def test_a_refused_save_shows_nothing(website: FakeWebsite, code: str) -> None:
    tools = gift_session(website, FakeNvidiaImages())
    assert call(tools) == {"error": code}
    assert tools.take_images() == []


def test_the_tool_refuses_bad_input_and_works_only_with_an_artist() -> None:
    nvidia = FakeNvidiaImages()
    assert call(gift_session(FakeWebsite()), '{"description":"cups"}') == {"error": "UNAVAILABLE"}
    tools = gift_session(FakeWebsite(), nvidia)
    assert call(tools, '{"description":"cups","style":"photo"}') == {"error": "INVALID_INPUT"}
    unsafe = gift_session(FakeWebsite(), FakeNvidiaImages(verdict='{"User Safety": "unsafe"}'))
    assert call(unsafe) == {"error": "UNSAFE"}
    assert nvidia.paint == []


def test_the_provider_yields_the_image_between_the_tool_round_and_the_answer() -> None:
    nvidia = FakeNvidia(
        sse_tool_call("draw_gift_idea", '{"description":"blue Nabeul cups"}'),
        sse_text("Here is an idea: an AI concept, not a product photo."),
    )
    tools = gift_session(FakeWebsite(), FakeNvidiaImages())
    items = asyncio.run(collect(provider(nvidia).stream(request(), None, tools)))
    assert items == [
        ToolStatus("draw_gift_idea"),
        ToolImage(IDEA_ID),
        ToolsDone(),
        "Here is an idea: an AI concept, not a product photo.",
    ]
    assert json.loads(nvidia.bodies[1]["messages"][-1]["content"].split("\n\n[")[0]) == json.loads(
        drawn(IDEA_ID)
    )


def test_the_worker_sends_an_image_event_in_order() -> None:
    prov = Scripted([ToolStatus("draw_gift_idea"), ToolImage(IDEA_ID), "An idea for you."])
    events = asyncio.run(run(prov, gift_session(FakeWebsite())))
    assert [e["type"] for e in events] == ["status", "image", "delta", "done"]
    assert events[1] == {**events[1], "id": IDEA_ID, "seq": 1}
    # Without a tool session there is never an image event.
    events = asyncio.run(run(Scripted([ToolImage(IDEA_ID), "Hi"]), None))
    assert [e["type"] for e in events] == ["delta", "done"]


def test_only_buyers_get_the_drawing_rules_in_the_prompt() -> None:
    buyer = build_system_prompt(request(), tools_on=True)
    assert "draw_gift_idea" in buyer and "not a product" in buyer
    assert "draw_gift_idea" not in build_system_prompt(request(), tools_on=False)
    coordinator = request(personas=("ASSOCIATION_COORDINATOR",))
    assert "draw_gift_idea" not in build_system_prompt(coordinator, tools_on=True)


def test_a_slow_service_ends_at_the_deadline_without_an_image() -> None:
    async def slow(req: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200, json={})

    slow_artist = GiftArtist(settings(), transport=httpx.MockTransport(slow))
    slow_artist.settings.image_safety_timeout_seconds = 0.05  # shorten for the test only
    with pytest.raises(DrawError) as error:
        draw(slow_artist, "a gift")
    assert error.value.code == "UNAVAILABLE"
    assert slow_artist.budget.used == 0  # nothing was spent: the check never answered


def test_a_slow_painting_has_its_own_deadline_after_a_quick_check() -> None:
    async def slow_paint(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/chat/completions"):
            reply = {"choices": [{"message": {"content": '{"User Safety": "safe"}'}}]}
            return httpx.Response(200, json=reply)
        await asyncio.sleep(5)
        return httpx.Response(200, json={})

    artist = GiftArtist(settings(), transport=httpx.MockTransport(slow_paint))
    artist.settings.image_timeout_seconds = 0.05  # shorten for the test only
    with pytest.raises(DrawError) as error:
        draw(artist, "a gift")
    assert error.value.code == "UNAVAILABLE"


def test_a_whole_drawing_fits_in_the_routers_tool_round() -> None:
    with pytest.raises(ValueError, match="must fit in NASJ_CHAT_TOOL_ROUND_SECONDS"):
        settings(image_safety_timeout_seconds=10, image_timeout_seconds=25, tool_round_seconds=40)
    with pytest.raises(ValueError, match="below the whole answer"):
        settings(tool_round_seconds=50, provider_timeout_seconds=50)
    s = settings()
    assert (
        s.image_safety_timeout_seconds + s.image_timeout_seconds + s.tool_timeout_seconds
        <= s.tool_round_seconds
        < s.provider_timeout_seconds
    )
