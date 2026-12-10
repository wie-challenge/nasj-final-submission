"""Read tools: a small client for the website's internal MCP endpoint, one session per chat.

The website (NestJS) owns the tools and every permission check. This side only lists the
tools, offers the allowed ones to the model and runs the model's calls with the request's
short-lived token. Protocol: MCP over HTTP, stateless JSON-RPC 2.0 (`tools/list`,
`tools/call`); the endpoint answers with JSON or one SSE frame.

One tool runs here instead: `draw_gift_idea`. The website lists it (buyers only) and signs it
into the token, but only the worker holds the image model key, so the worker draws the image
(images.py) and saves it for the buyer through POST /internal/gift-ideas with the same token.

Agent mode: the website's `propose_*` tools return an `action` next to their result. The
session takes it out (the model never sees or repeats it) and the worker sends it to the widget
as an `action` event, where only the user's click carries it out.

Nothing here is logged: not the token, not the arguments, not the results.
"""

import asyncio
import base64
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, get_args
from uuid import uuid4

import httpx
from pydantic import SecretStr

from nasj_ai.assistant_v1.images import DrawError, GiftArtist
from nasj_ai.assistant_v1.schemas import ToolName

KNOWN_TOOLS: frozenset[str] = frozenset(get_args(ToolName))
PROTOCOL_VERSION = "2025-06-18"
MAX_RESPONSE_BYTES = 64 * 1024
MAX_RESULT_CHARS = 6000
GIFT_TOOL = "draw_gift_idea"
MAX_ACTIONS = 3  # ASSISTANT_MAX_ACTIONS_PER_ANSWER on the website
UPLOAD_ID = re.compile(r"^[a-z0-9]{20,40}$")
# What the model is told after a drawing; the widget shows the image under its answer.
DRAWN_NOTE = (
    "The image is now shown to the buyer, labelled as an AI concept image, with a button to "
    "use it for a custom request. To send it as a custom request, call propose_custom_request "
    "with this ideaId. Do not describe it in detail or promise that artisans will make it "
    "exactly like this."
)


def drawn(idea_id: str) -> str:
    return json.dumps({"shown": True, "ideaId": idea_id, "note": DRAWN_NOTE})


@dataclass(frozen=True)
class ToolStatus:
    """Yielded by a provider while a tool runs; the worker turns it into a `status` event."""

    tool: str


@dataclass(frozen=True)
class ToolsDone:
    """Yielded when a round of tool calls has finished. Progress only: the router's wait for
    the model starts again here, so slow tools (bounded by their own timeouts) never count
    against the model's first-token wait. The worker sends nothing for it."""


@dataclass(frozen=True)
class ToolImage:
    """Yielded after draw_gift_idea saved an image; the worker turns it into an `image` event."""

    id: str


@dataclass(frozen=True)
class ToolAction:
    """A proposal from a propose_* tool; the worker turns it into an `action` event."""

    action: dict[str, Any]


class ToolError(Exception):
    """Safe tool failure; never carries the token, arguments or response body."""


class ToolSession:
    def __init__(
        self,
        url: str,
        token: SecretStr,
        allowed: Iterable[str],
        *,
        timeout_seconds: float = 10,
        max_calls: int = 4,
        transport: httpx.AsyncBaseTransport | None = None,
        artist: GiftArtist | None = None,
    ) -> None:
        self.url = url
        self.artist = artist
        self.images: list[str] = []
        self.drew = False
        self.actions: list[dict[str, Any]] = []
        self._proposed: set[str] = set()  # every card sent in this request, to skip repeats
        self._token = token
        self.allowed = frozenset(allowed) & KNOWN_TOOLS
        self.timeout_seconds = timeout_seconds
        self.max_calls = max_calls
        self.transport = transport
        self.calls = 0
        self._specs: list[dict[str, Any]] | None = None
        self._lock = asyncio.Lock()

    async def specs(self) -> list[dict[str, Any]]:
        """Tools in OpenAI `tools` format. Fetched once; on any failure the answer goes on
        without tools rather than failing."""
        async with self._lock:
            if self._specs is None:
                try:
                    result = await self._rpc("tools/list", {})
                    self._specs = self._convert(result.get("tools"))
                except ToolError:
                    self._specs = []
            return self._specs

    @property
    def offered(self) -> frozenset[str]:
        return frozenset(s["function"]["name"] for s in self._specs or [])

    def can_call(self) -> bool:
        return self.calls < self.max_calls

    def next_tier(self) -> None:
        """A fallback model starts over: it gets its own calls. Cards already shown and the
        one drawing per message stay counted. With the cached tool list, two tiers make at most
        1 + 2 * max_calls requests, under the website's 10 per chat request."""
        self.calls = 0

    async def call(self, name: str, arguments: str) -> str:
        """Run one tool call; always returns text for the model, never raises."""
        if name not in self.offered:
            return json.dumps({"error": "UNKNOWN_TOOL"})
        if not self.can_call():
            return json.dumps({"error": "TOO_MANY_CALLS"})
        self.calls += 1
        try:
            parsed = json.loads(arguments or "{}")
        except ValueError:
            return json.dumps({"error": "INVALID_INPUT"})
        if not isinstance(parsed, dict):
            return json.dumps({"error": "INVALID_INPUT"})
        if name == GIFT_TOOL:
            return await self._draw(parsed)
        try:
            result = await self._rpc("tools/call", {"name": name, "arguments": parsed})
        except ToolError:
            return json.dumps({"error": "UNAVAILABLE"})
        content = result.get("content")
        texts = [
            part["text"]
            for part in content or []
            if isinstance(part, dict)
            and part.get("type") == "text"
            and isinstance(part.get("text"), str)
        ]
        text = "\n".join(texts) or json.dumps({"error": "EMPTY_RESULT"})
        if name.startswith("propose_"):
            return self._take_action(text)
        return text[:MAX_RESULT_CHARS]

    def _take_action(self, text: str) -> str:
        """Keeps a proposal's action for the widget; the model gets the rest of the result."""
        try:
            result = json.loads(text)
        except ValueError:
            return json.dumps({"error": "UNAVAILABLE"})
        if not isinstance(result, dict):
            return json.dumps({"error": "UNAVAILABLE"})
        action = result.pop("action", None)
        if isinstance(action, dict):
            key = json.dumps(action, sort_keys=True)
            if key not in self._proposed:
                if len(self._proposed) >= MAX_ACTIONS:
                    return json.dumps({"error": "TOO_MANY_PROPOSALS"})
                self._proposed.add(key)
                self.actions.append(action)
        return json.dumps(result)[:MAX_RESULT_CHARS]

    def take_actions(self) -> list[ToolAction]:
        """Proposals made since the last call, each reported once."""
        taken, self.actions = self.actions, []
        return [ToolAction(action) for action in taken]

    def take_images(self) -> list[ToolImage]:
        """Images saved since the last call, each reported once."""
        taken, self.images = self.images, []
        return [ToolImage(image) for image in taken]

    async def _draw(self, arguments: dict[str, Any]) -> str:
        if self.artist is None or not self.artist.available:
            return json.dumps({"error": "UNAVAILABLE"})
        if self.drew:
            return json.dumps({"error": "ONE_PER_MESSAGE"})
        if set(arguments) != {"description"}:
            return json.dumps({"error": "INVALID_INPUT"})
        # Set before the first await: two calls in the same round never both draw.
        self.drew = True
        try:
            jpeg = await self.artist.draw(arguments["description"])
        except DrawError as error:
            return json.dumps({"error": error.code})
        code, image = await self._save(jpeg)
        if image is None:
            return json.dumps({"error": code})
        self.images.append(image)
        return drawn(image)

    async def _save(self, jpeg: bytes) -> tuple[str, str | None]:
        """Stores the image for the buyer on the website; returns (code, upload id)."""
        url = self.url.removesuffix("/internal/mcp") + "/internal/gift-ideas"
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                trust_env=False,
                follow_redirects=False,
                transport=self.transport,
            ) as client:
                response = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {self._token.get_secret_value()}"},
                    json={"base64": base64.b64encode(jpeg).decode()},
                )
            body = response.json()
        except (httpx.HTTPError, ValueError):
            return "UNAVAILABLE", None
        if not isinstance(body, dict):
            return "UNAVAILABLE", None
        if response.status_code == 201 and UPLOAD_ID.match(str(body.get("id", ""))):
            return "ok", str(body["id"])
        if response.status_code == 429 and body.get("code") in ("DAILY_LIMIT", "ONE_PER_MESSAGE"):
            return str(body["code"]), None
        return "UNAVAILABLE", None

    def _convert(self, tools: object) -> list[dict[str, Any]]:
        if not isinstance(tools, list):
            raise ToolError()
        specs: list[dict[str, Any]] = []
        for tool in tools:
            if not isinstance(tool, dict):
                continue
            name, description, schema = (
                tool.get("name"),
                tool.get("description"),
                tool.get("inputSchema"),
            )
            if name not in self.allowed or not isinstance(schema, dict):
                continue
            parameters = {k: v for k, v in schema.items() if k != "$schema"}
            specs.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": description if isinstance(description, str) else "",
                        "parameters": parameters,
                    },
                }
            )
        return specs

    async def _rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        request_id = str(uuid4())
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                trust_env=False,
                follow_redirects=False,
                transport=self.transport,
            ) as client:
                response = await client.post(
                    self.url,
                    headers={
                        "Authorization": f"Bearer {self._token.get_secret_value()}",
                        "Content-Type": "application/json",
                        "Accept": "application/json, text/event-stream",
                        "MCP-Protocol-Version": PROTOCOL_VERSION,
                    },
                    json={"jsonrpc": "2.0", "id": request_id, "method": method, "params": params},
                )
        except httpx.HTTPError as error:
            raise ToolError() from error
        if response.status_code != 200 or len(response.content) > MAX_RESPONSE_BYTES:
            raise ToolError()
        message = _decode(response)
        if not isinstance(message, dict):
            raise ToolError()
        result = message.get("result")
        if (
            message.get("jsonrpc") != "2.0"
            or message.get("id") != request_id
            or not isinstance(result, dict)
        ):
            raise ToolError()
        return result


def _decode(response: httpx.Response) -> object:
    kind = response.headers.get("content-type", "").split(";")[0].strip()
    try:
        if kind == "application/json":
            return response.json()
        if kind == "text/event-stream":
            # Stateless answers carry the JSON-RPC response in one `data:` frame.
            for line in reversed(response.text.splitlines()):
                if line.startswith("data:"):
                    return json.loads(line[5:].strip())
    except ValueError as error:
        raise ToolError() from error
    raise ToolError()
