"""Voice output: read one of Nasouj's answers aloud.

The website sends the answer's text on its own queue, ``nasouj.speak.v1``, and waits for
exactly one reply: ``speech`` (MP3, base64) or ``error``. ElevenLabs is the only engine: the
NVIDIA key has no text-to-speech model. Arabic is spoken with a standard accent, not a
Tunisian one, and Derja written in Latin letters ("3aslema") is read poorly.

Credits are scarce (free plan), so the same text is served from a small in-memory cache, and
a daily character cap covers all users. The text and audio are never written to disk or logged.
"""

import asyncio
import base64
import hashlib
import re
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any, Literal
from uuid import UUID

import httpx
from aio_pika.abc import AbstractIncomingMessage
from pydantic import Field, ValidationError

from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.schemas import StrictModel
from nasj_ai.assistant_v1.voice import DailyVoiceBudget

SPEAK_QUEUE = "nasouj.speak.v1"
ELEVENLABS_TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}"
# 32 kbps MP3 is about 4 KB a second: clear for speech, small on the broker.
OUTPUT_FORMAT = "mp3_22050_32"
MAX_TEXT = 1500  # same limit as the website contract
MAX_AUDIO_BYTES = 1_000_000  # about 4 minutes at 32 kbps; 1,500 characters take about 2
MAX_MESSAGE_BYTES = 4 * MAX_TEXT * 4 + 1024  # UTF-8 worst case, JSON escaping, envelope
CACHE_ENTRIES = 40
CACHE_BYTES = 20_000_000
EventSender = Callable[[dict[str, Any]], Awaitable[None]]


class SpeakRequest(StrictModel):
    version: Literal[1]
    requestId: UUID
    deadline: int = Field(strict=True, gt=0)
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class SpeechError(Exception):
    """No audio. ``reason`` is a short code for the worker log, never user text."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


_BIDI = re.compile("[‎‏‪-‮⁦-⁩]")
_URL = re.compile(r"https?://\S+")
_MARKUP = re.compile(r"[*_#`>|~\[\]]+")
_CODE = re.compile(r"[^a-z0-9_]")


def speakable(text: str) -> str:
    """The answer as it should be heard: no links, Markdown marks or direction marks."""
    text = _BIDI.sub("", text)
    text = _URL.sub("", text)
    text = _MARKUP.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()[:MAX_TEXT]


def error_reason(reply: httpx.Response) -> str:
    """ElevenLabs' own error code (for example quota_exceeded), else the HTTP status."""
    try:
        detail = reply.json().get("detail")
        code = detail.get("code") or detail.get("status") if isinstance(detail, dict) else None
    except (ValueError, AttributeError):
        code = None
    if isinstance(code, str) and code:
        return _CODE.sub("_", code.lower())[:40]
    return f"http_{reply.status_code}"


class SpeechCache:
    """Least recently used MP3s, bounded by count and bytes."""

    def __init__(self, entries: int = CACHE_ENTRIES, max_bytes: int = CACHE_BYTES) -> None:
        self.entries = entries
        self.max_bytes = max_bytes
        self.items: OrderedDict[str, bytes] = OrderedDict()
        self.size = 0

    def get(self, key: str) -> bytes | None:
        audio = self.items.get(key)
        if audio is not None:
            self.items.move_to_end(key)
        return audio

    def put(self, key: str, audio: bytes) -> None:
        if key in self.items:
            return
        self.items[key] = audio
        self.size += len(audio)
        while len(self.items) > self.entries or self.size > self.max_bytes:
            _, old = self.items.popitem(last=False)
            self.size -= len(old)


class Speaker:
    def __init__(
        self, settings: ChatSettings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        self.transport = transport
        self.budget = DailyVoiceBudget(settings.max_daily_speech_chars)
        self.cache = SpeechCache()

    @property
    def available(self) -> bool:
        return self.settings.elevenlabs_api_key is not None

    def key_for(self, text: str) -> str:
        s = self.settings
        return hashlib.sha256(
            f"{s.elevenlabs_tts_model}\0{s.elevenlabs_voice_id}\0{text}".encode()
        ).hexdigest()

    async def speak(self, text: str) -> tuple[bytes, bool]:
        """MP3 bytes and whether they came from the cache."""
        text = speakable(text)
        if not text:
            raise SpeechError("empty")
        key = self.key_for(text)
        if (audio := self.cache.get(key)) is not None:
            return audio, True
        if self.settings.elevenlabs_api_key is None:
            raise SpeechError("no_key")
        if not self.budget.spend(len(text)):
            raise SpeechError("daily_cap")
        async with httpx.AsyncClient(
            timeout=self.settings.speech_timeout_seconds,
            trust_env=False,
            follow_redirects=False,
            transport=self.transport,
        ) as client:
            reply = await client.post(
                ELEVENLABS_TTS_URL.format(voice=self.settings.elevenlabs_voice_id),
                params={"output_format": OUTPUT_FORMAT},
                headers={
                    "xi-api-key": self.settings.elevenlabs_api_key.get_secret_value(),
                    "Accept": "audio/mpeg",
                },
                json={"text": text, "model_id": self.settings.elevenlabs_tts_model},
            )
        if reply.status_code != 200:
            raise SpeechError(error_reason(reply))
        audio = reply.content
        if not audio or len(audio) > MAX_AUDIO_BYTES:
            raise SpeechError("bad_audio")
        self.cache.put(key, audio)
        return audio, False


async def handle_speak(
    message: AbstractIncomingMessage, speaker: Speaker, send: EventSender
) -> str:
    """One text in, one event out. Same discard rules as chat and voice requests."""
    async with message.process(requeue=False):
        if message.redelivered:
            return "redelivered"
        if len(message.body) > MAX_MESSAGE_BYTES:
            return "invalid"
        try:
            request = SpeakRequest.model_validate_json(message.body)
        except ValidationError:
            return "invalid"
        now = time.time() * 1000
        if (
            str(request.requestId) != message.correlation_id
            or not message.reply_to
            or not message.reply_to.startswith("amq.gen-")
            or request.deadline > now + 31000
        ):
            return "invalid"
        if request.deadline <= now:
            return "expired"

        async def reply(kind: str, **fields: Any) -> None:
            await send(
                {
                    "version": 1,
                    "requestId": str(request.requestId),
                    "seq": 0,
                    "type": kind,
                    **fields,
                }
            )

        try:
            async with asyncio.timeout((request.deadline - time.time() * 1000) / 1000):
                audio, cached = await speaker.speak(request.text)
        except TimeoutError:
            await reply("error", code="ASSISTANT_TIMEOUT")
            return "timeout"
        except SpeechError as error:
            await reply("error", code="ASSISTANT_UNAVAILABLE")
            return f"error:{error.reason}"
        except httpx.HTTPError:
            await reply("error", code="ASSISTANT_UNAVAILABLE")
            return "error:network"
        await reply("speech", audio=base64.b64encode(audio).decode(), format="mp3")
        return "done:cache" if cached else "done:elevenlabs"
