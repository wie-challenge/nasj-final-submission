"""Voice input: turn a short recording into text the user edits before sending.

The website sends WAV (PCM 16-bit, mono, 16 kHz, at most 30 s) on its own queue,
``nasouj.transcribe.v1``, and waits for exactly one reply: a ``transcript`` or an ``error``.
ElevenLabs Scribe is tried first (it writes Derja as spoken, with French words in Latin
script); Nemotron Omni on the NVIDIA key is the fallback. The audio is kept in memory only:
never written to disk, logged or stored.
"""

import asyncio
import base64
import datetime
import io
import json
import re
import time
import wave
from collections.abc import Awaitable, Callable
from typing import Any, Literal
from uuid import UUID

import httpx
from aio_pika.abc import AbstractIncomingMessage
from pydantic import Field, ValidationError

from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.safeguards import BudgetExceededError, BudgetGuard
from nasj_ai.assistant_v1.schemas import StrictModel

TRANSCRIBE_QUEUE = "nasouj.transcribe.v1"
ELEVENLABS_STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"
RATE = 16000
MAX_SECONDS = 30.5
MAX_AUDIO_BASE64 = 4 * ((44 + RATE * 2 * 30 + 4096 + 2) // 3)
MAX_MESSAGE_BYTES = MAX_AUDIO_BASE64 + 4096
MAX_TEXT = 500  # the widget's input box holds 500 characters
EventSender = Callable[[dict[str, Any]], Awaitable[None]]
Provider = Literal["elevenlabs", "omni"]

LANGUAGE_HINT = {
    "en": "The speaker probably speaks English.",
    "fr": "The speaker probably speaks French.",
    "ar": "The speaker probably speaks Tunisian Arabic (Derja), often mixed with French words: "
    "write Arabic words in Arabic script and French words in Latin script.",
}


# Arabic is never forced: Derja mixes in French, and "ara" made it worse.
FORCED_CODE = {"en": "eng", "fr": "fra"}


class TranscribeRequest(StrictModel):
    version: Literal[1]
    requestId: UUID
    deadline: int = Field(strict=True, gt=0)
    language: Literal["en", "fr", "ar"]
    # True when the user chose English or French in Nasouj's settings.
    force: bool = False
    audio: str = Field(min_length=64, max_length=MAX_AUDIO_BASE64)


class VoiceError(Exception):
    """No transcript. The user sees a generic message and can type instead."""


def wav_seconds(data: bytes) -> float | None:
    """Length of a WAV that is exactly PCM 16-bit, mono, 16 kHz; None for anything else."""
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            if (
                wav.getnchannels() != 1
                or wav.getsampwidth() != 2
                or wav.getframerate() != RATE
                or wav.getcomptype() != "NONE"
            ):
                return None
            return wav.getnframes() / RATE
    except (wave.Error, EOFError):
        return None


_BIDI = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")
# Scribe hears "NSJ" as "NSG"; order codes are NSJ-<digits> on NASJ.
_ORDER = re.compile(r"\bN\s*S\s*[GJ]\s*[-–.]?\s*(\d{1,6})\b", re.IGNORECASE)


def tidy(text: str) -> str:
    text = _BIDI.sub("", text)
    text = _ORDER.sub(lambda m: f"NSJ-{m.group(1)}", text)
    return re.sub(r"\s+", " ", text).strip()[:MAX_TEXT]


class DailyVoiceBudget:
    """Audio seconds per UTC day, in memory: a restart resets it (bounded by worker restarts)."""

    def __init__(self, max_seconds: int, today: Callable[[], datetime.date] | None = None):
        self.max_seconds = max_seconds
        self.today = today or (lambda: datetime.datetime.now(datetime.UTC).date())
        self.day = self.today()
        self.used = 0.0

    def spend(self, seconds: float) -> bool:
        if self.today() != self.day:
            self.day, self.used = self.today(), 0.0
        if self.used + seconds > self.max_seconds:
            return False
        self.used += seconds
        return True


class Transcriber:
    def __init__(
        self,
        settings: ChatSettings,
        budget_guard: BudgetGuard | None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.guard = budget_guard
        self.transport = transport
        self.budget = DailyVoiceBudget(settings.max_daily_voice_seconds)

    @property
    def available(self) -> bool:
        return self.settings.elevenlabs_api_key is not None or (
            self.settings.provider == "openai_compatible"
            and bool(self.settings.voice_fallback_model.strip())
        )

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self.settings.voice_timeout_seconds,
            trust_env=False,
            follow_redirects=False,
            transport=self.transport,
        )

    async def elevenlabs(self, wav: bytes, code: str | None = None) -> str:
        assert self.settings.elevenlabs_api_key is not None
        async with self._client() as client:
            reply = await client.post(
                ELEVENLABS_STT_URL,
                headers={"xi-api-key": self.settings.elevenlabs_api_key.get_secret_value()},
                # Auto-detect by default: it handles code-switching; "ara" made Derja worse.
                data={"model_id": self.settings.elevenlabs_stt_model}
                | ({"language_code": code} if code else {}),
                files={"file": ("voice.wav", wav, "audio/wav")},
            )
        if reply.status_code != 200 or len(reply.content) > 100_000:
            raise VoiceError()
        text = reply.json().get("text")
        if not isinstance(text, str):
            raise VoiceError()
        return text

    async def omni(self, wav: bytes, language: str) -> str:
        assert self.settings.api_key is not None
        body: dict[str, Any] = {
            "model": self.settings.voice_fallback_model.strip(),
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Transcribe this recording exactly, word for word. "
                            + LANGUAGE_HINT[language]
                            + " Reply with the transcript only.",
                        },
                        {
                            "type": "input_audio",
                            "input_audio": {
                                "data": base64.b64encode(wav).decode(),
                                "format": "wav",
                            },
                        },
                    ],
                }
            ],
            "max_tokens": 400,
            "temperature": 0,
            "stream": False,
        }
        if self.settings.disable_thinking:
            body["chat_template_kwargs"] = {"enable_thinking": False}
        if self.guard is None:
            raise VoiceError()
        try:
            reservation = await self.guard.reserve_request(
                prompt_bytes=len(json.dumps(body)), max_output_tokens=400
            )
        except BudgetExceededError as error:
            raise VoiceError() from error
        content = ""
        try:
            async with self._client() as client:
                reply = await client.post(
                    self.settings.api_base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": f"Bearer {self.settings.api_key.get_secret_value()}"},
                    json=body,
                )
            if reply.status_code != 200 or len(reply.content) > 100_000:
                raise VoiceError()
            content = str(reply.json()["choices"][0]["message"].get("content") or "")
            return content
        except (ValueError, KeyError, TypeError, IndexError) as error:
            raise VoiceError() from error
        finally:
            await self.guard.reconcile_usage(
                reservation, output_chars=len(content), output_bytes=len(content.encode())
            )

    async def transcribe(
        self, wav: bytes, language: str, force: bool = False
    ) -> tuple[str, Provider]:
        code = FORCED_CODE.get(language) if force else None
        attempts: list[tuple[Provider, Callable[[], Awaitable[str]]]] = []
        if self.settings.elevenlabs_api_key is not None:
            attempts.append(("elevenlabs", lambda: self.elevenlabs(wav, code)))
        if self.settings.provider == "openai_compatible" and self.settings.voice_fallback_model:
            attempts.append(("omni", lambda: self.omni(wav, language)))
        for name, attempt in attempts:
            try:
                text = await asyncio.wait_for(attempt(), self.settings.voice_timeout_seconds)
                return tidy(text), name
            except (VoiceError, httpx.HTTPError, TimeoutError, ValueError):
                continue
        raise VoiceError()


async def handle_transcribe(
    message: AbstractIncomingMessage, transcriber: Transcriber, send: EventSender
) -> str:
    """One recording in, one event out. Same discard rules as chat requests."""
    async with message.process(requeue=False):
        if message.redelivered:
            return "redelivered"
        if len(message.body) > MAX_MESSAGE_BYTES:
            return "invalid"
        try:
            request = TranscribeRequest.model_validate_json(message.body)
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
            wav = base64.b64decode(request.audio, validate=True)
        except ValueError:
            return "invalid"
        seconds = wav_seconds(wav)
        if seconds is None or seconds > MAX_SECONDS:
            await reply("error", code="ASSISTANT_UNAVAILABLE")
            return "invalid_audio"
        if not transcriber.available or not transcriber.budget.spend(seconds):
            await reply("error", code="ASSISTANT_UNAVAILABLE")
            return "unavailable"
        try:
            async with asyncio.timeout((request.deadline - time.time() * 1000) / 1000):
                text, provider = await transcriber.transcribe(wav, request.language, request.force)
        except TimeoutError:
            await reply("error", code="ASSISTANT_TIMEOUT")
            return "timeout"
        except VoiceError:
            await reply("error", code="ASSISTANT_UNAVAILABLE")
            return "unavailable"
        await reply("transcript", text=text, provider=provider)
        return f"done:{provider}"
