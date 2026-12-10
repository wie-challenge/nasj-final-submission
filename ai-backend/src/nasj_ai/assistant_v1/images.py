"""Gift idea images (the `draw_gift_idea` tool, buyers only).

The chat model writes a short English description of a handmade gift; this module checks it,
draws one concept image and hands back JPEG bytes. The website stores the image for the
buyer (POST /internal/gift-ideas, 5 per user per day) and labels it "AI concept image, not a
product photo"; the buyer may then use it as the photo of a custom request.

Models, tested on the NVIDIA key on 6 Dec 2026:
- safety: nvidia/llama-3.1-nemotron-safety-guard-8b-v3 answered in about a second and flagged
  nudity, hate symbols and brand logos (nemotron-3.5-content-safety was not on the key).
- image: black-forest-labs/flux.2-klein-4b, about 5 s for 1024x1024; the endpoint refuses a
  seed and more than 4 steps. FLUX.1 schnell/dev timed out; Stable Diffusion was not on the key.

Fails closed: if the safety check cannot answer, nothing is drawn. Nothing is logged here.
"""

import asyncio
import base64
import datetime
import json
from collections.abc import Callable

import httpx

from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.safeguards import redact_sensitive_text

MAX_DESCRIPTION_CHARS = 300
MAX_IMAGE_BYTES = 2 * 1024 * 1024  # ASSISTANT_MAX_GIFT_IDEA_BYTES on the website
# Always added, so the picture reads as an object to be made, not a photo of a real product.
STYLE = (
    "Concept sketch of a handmade Tunisian craft piece, soft natural daylight, plain light "
    "linen background, the object alone, no people, no hands, no faces, no logos, no brand "
    "names, no text, no letters, no watermark"
)


class DrawError(Exception):
    """A safe code for the model: UNSAFE, INVALID_INPUT, BUSY or UNAVAILABLE."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class DailyImageBudget:
    """Images per UTC day for the whole worker, in memory (the website caps each user)."""

    def __init__(self, max_images: int, today: Callable[[], datetime.date] | None = None):
        self.max_images = max_images
        self.today = today or (lambda: datetime.datetime.now(datetime.UTC).date())
        self.day = self.today()
        self.used = 0

    def spend(self) -> bool:
        if self.today() != self.day:
            self.day, self.used = self.today(), 0
        if self.used >= self.max_images:
            return False
        self.used += 1
        return True


def clean_description(text: object) -> str:
    if not isinstance(text, str):
        raise DrawError("INVALID_INPUT")
    # One line, no personal data (the model may have copied some from the chat).
    cleaned = " ".join(redact_sensitive_text(text).split())
    if not 3 <= len(cleaned) <= MAX_DESCRIPTION_CHARS:
        raise DrawError("INVALID_INPUT")
    return cleaned


def is_safe(answer: str) -> bool:
    """The guard model answers JSON like {"User Safety": "safe"}; anything else is unsafe."""
    try:
        verdict = json.loads(answer.strip())
    except ValueError:
        return False
    return isinstance(verdict, dict) and verdict.get("User Safety") == "safe"


class GiftArtist:
    def __init__(
        self,
        settings: ChatSettings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport
        self.budget = DailyImageBudget(settings.max_daily_images)

    @property
    def available(self) -> bool:
        return (
            self.settings.provider == "openai_compatible"
            and self.settings.api_key is not None
            and bool(self.settings.image_url)
            and bool(self.settings.image_safety_model.strip())
        )

    def _client(self) -> httpx.AsyncClient:
        assert self.settings.api_key is not None
        # Per-step deadlines are set in draw(); this only stops a stuck connection.
        steps = self.settings.image_safety_timeout_seconds + self.settings.image_timeout_seconds
        return httpx.AsyncClient(
            timeout=steps,
            trust_env=False,
            follow_redirects=False,
            transport=self.transport,
            headers={
                "Authorization": f"Bearer {self.settings.api_key.get_secret_value()}",
                "Accept": "application/json",
            },
        )

    async def check(self, client: httpx.AsyncClient, description: str) -> None:
        try:
            reply = await client.post(
                self.settings.api_base_url.rstrip("/") + "/chat/completions",
                json={
                    "model": self.settings.image_safety_model,
                    "messages": [{"role": "user", "content": description}],
                    "max_tokens": 60,
                    "temperature": 0,
                },
            )
            answer = reply.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            raise DrawError("UNAVAILABLE") from error
        if reply.status_code != 200 or not isinstance(answer, str):
            raise DrawError("UNAVAILABLE")
        if not is_safe(answer):
            raise DrawError("UNSAFE")

    async def paint(self, client: httpx.AsyncClient, description: str) -> bytes:
        try:
            reply = await client.post(
                self.settings.image_url,
                json={
                    "prompt": f"{description}. {STYLE}",
                    "width": 1024,
                    "height": 1024,
                    "steps": 4,
                },
            )
            if reply.status_code != 200:
                raise DrawError("UNAVAILABLE")
            artifact = reply.json()["artifacts"][0]
            # The provider's own filter blanks some images instead of failing the call.
            if artifact.get("finishReason") != "SUCCESS":
                raise DrawError("UNSAFE")
            jpeg = base64.b64decode(artifact["base64"], validate=True)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
            raise DrawError("UNAVAILABLE") from error
        if not jpeg.startswith(b"\xff\xd8\xff") or len(jpeg) > MAX_IMAGE_BYTES:
            raise DrawError("UNAVAILABLE")
        return jpeg

    async def draw(self, description: object) -> bytes:
        """JPEG bytes for one gift idea, or a DrawError with a safe code."""
        if not self.available:
            raise DrawError("UNAVAILABLE")
        text = clean_description(description)
        try:
            async with self._client() as client:
                async with asyncio.timeout(self.settings.image_safety_timeout_seconds):
                    await self.check(client, text)
                if not self.budget.spend():
                    raise DrawError("BUSY")
                async with asyncio.timeout(self.settings.image_timeout_seconds):
                    return await self.paint(client, text)
        except TimeoutError as error:
            raise DrawError("UNAVAILABLE") from error
