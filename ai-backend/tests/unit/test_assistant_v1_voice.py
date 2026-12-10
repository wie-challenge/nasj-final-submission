"""Voice input: WAV checks, ElevenLabs first then Omni, cleanup, daily cap, queue handling."""

import asyncio
import base64
import datetime
import io
import json
import time
import wave
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest

from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.providers import budget_guard_for
from nasj_ai.assistant_v1.voice import (
    DailyVoiceBudget,
    Transcriber,
    VoiceError,
    handle_transcribe,
    tidy,
    wav_seconds,
)

CONTRACT = Path(__file__).parents[3] / "website" / "packages" / "contracts" / "src" / "assistant.ts"


def wav(seconds: float = 2.0, rate: int = 16000, channels: int = 1, width: int = 2) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(b"\x00" * int(seconds * rate) * channels * width)
    return out.getvalue()


def settings(**overrides: Any) -> ChatSettings:
    payload: dict[str, Any] = {
        "amqp_url": "amqp://unused:unused@localhost/",
        "provider": "openai_compatible",
        "api_key": "nvapi-test-secret-key-1234567890",
        "model": "primary-model",
        "elevenlabs_api_key": "eleven-test-key-1234567890",
        "voice_fallback_model": "omni-model",
    }
    payload.update(overrides)
    return ChatSettings.model_validate(payload)


class Services:
    """ElevenLabs and NVIDIA together: `down` lists hosts that answer 503."""

    def __init__(self, down: tuple[str, ...] = (), eleven_text: str = "عسلامة NSG 1008") -> None:
        self.down = down
        self.eleven_text = eleven_text
        self.seen: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.seen.append(req)
        if req.url.host in self.down:
            return httpx.Response(503)
        if req.url.host == "api.elevenlabs.io":
            return httpx.Response(200, json={"text": self.eleven_text, "language_code": "ara"})
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "Where is my order?"}}]}
        )


def transcriber(services: Services, **overrides: Any) -> Transcriber:
    s = settings(**overrides)
    return Transcriber(s, budget_guard_for(s), transport=httpx.MockTransport(services))


# --- Audio and text ---------------------------------------------------------------------------


def test_only_pcm16_mono_16k_wav_is_accepted() -> None:
    assert wav_seconds(wav(2.5)) == pytest.approx(2.5)
    assert wav_seconds(wav(rate=44100)) is None
    assert wav_seconds(wav(channels=2)) is None
    assert wav_seconds(wav(width=1)) is None
    assert wav_seconds(b"RIFF....WAVEjunk") is None
    assert wav_seconds(b"\x1aE\xdf\xa3 webm") is None


def test_transcript_cleanup_fixes_order_codes_and_bidi_marks() -> None:
    assert tidy("الـ commande متاعي NSG 1008 وين") == "الـ commande متاعي NSJ-1008 وين"
    assert tidy("order nsj-12 and N S J 345") == "order NSJ-12 and NSJ-345"
    assert tidy("\u202bنحب\u202c   كادو\n") == "نحب كادو"
    assert len(tidy("a " * 600)) == 500


def test_daily_cap_counts_seconds_and_resets_each_day() -> None:
    day = [datetime.date(2026, 12, 6)]
    budget = DailyVoiceBudget(60, today=lambda: day[0])
    assert budget.spend(30) and budget.spend(30)
    assert not budget.spend(1)
    day[0] = datetime.date(2026, 12, 7)
    assert budget.spend(30)


# --- Providers --------------------------------------------------------------------------------


def test_elevenlabs_is_first_with_scribe_v2_and_auto_language() -> None:
    services = Services()
    text, provider = asyncio.run(transcriber(services).transcribe(wav(), "ar"))
    assert (text, provider) == ("عسلامة NSJ-1008", "elevenlabs")
    [req] = services.seen
    assert str(req.url) == "https://api.elevenlabs.io/v1/speech-to-text"
    assert req.headers["xi-api-key"] == "eleven-test-key-1234567890"
    body = req.content.decode("latin-1")
    assert 'name="model_id"' in body and "scribe_v2" in body
    assert "language_code" not in body
    assert "authorization" not in req.headers  # the NVIDIA key never goes to ElevenLabs


def test_a_chosen_english_or_french_is_sent_but_arabic_never_is() -> None:
    services = Services()
    asyncio.run(transcriber(services).transcribe(wav(), "fr", force=True))
    asyncio.run(transcriber(services).transcribe(wav(), "ar", force=True))
    french, arabic = (req.content.decode("latin-1") for req in services.seen)
    assert 'name="language_code"' in french and "fra" in french
    assert "language_code" not in arabic


def test_omni_takes_over_with_wav_and_a_language_hint() -> None:
    services = Services(down=("api.elevenlabs.io",))
    text, provider = asyncio.run(transcriber(services).transcribe(wav(), "fr"))
    assert (text, provider) == ("Where is my order?", "omni")
    sent = json.loads(services.seen[-1].content)
    assert sent["model"] == "omni-model"
    prompt, audio = sent["messages"][0]["content"]
    assert "French" in prompt["text"]
    assert audio["input_audio"]["format"] == "wav"
    assert "xi-api-key" not in services.seen[-1].headers


def test_without_an_elevenlabs_key_omni_is_used_directly() -> None:
    services = Services()
    _, provider = asyncio.run(
        transcriber(services, elevenlabs_api_key=None).transcribe(wav(), "en")
    )
    assert provider == "omni"
    assert [r.url.host for r in services.seen] == ["integrate.api.nvidia.com"]


def test_both_failing_is_a_voice_error() -> None:
    services = Services(down=("api.elevenlabs.io", "integrate.api.nvidia.com"))
    with pytest.raises(VoiceError):
        asyncio.run(transcriber(services).transcribe(wav(), "en"))


def test_fake_provider_without_elevenlabs_has_no_voice() -> None:
    s = ChatSettings.model_validate({"amqp_url": "amqp://u:p@localhost/", "provider": "fake"})
    assert not Transcriber(s, None).available


# --- Queue handling ---------------------------------------------------------------------------


class Process:
    async def __aenter__(self) -> None:
        pass

    async def __aexit__(self, *args: Any) -> None:
        pass


class Message:
    def __init__(self, audio: bytes | None = None, **overrides: Any) -> None:
        request_id = str(uuid4())
        self.body = json.dumps(
            {
                "version": 1,
                "requestId": request_id,
                "deadline": int(time.time() * 1000) + 20000,
                "language": "ar",
                "audio": base64.b64encode(audio if audio is not None else wav()).decode(),
            }
        ).encode()
        self.correlation_id = request_id
        self.reply_to = "amq.gen-test"
        self.redelivered = False
        self.__dict__.update(overrides)

    def process(self, **kwargs: Any) -> Process:
        return Process()


def handle(message: Message, t: Transcriber) -> tuple[str, list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []

    async def send(event: dict[str, Any]) -> None:
        events.append(event)

    outcome = asyncio.run(handle_transcribe(message, t, send))  # type: ignore[arg-type]
    return outcome, events


def test_one_recording_gives_one_transcript_event() -> None:
    message = Message()
    outcome, events = handle(message, transcriber(Services()))
    assert outcome == "done:elevenlabs"
    assert events == [
        {
            "version": 1,
            "requestId": message.correlation_id,
            "seq": 0,
            "type": "transcript",
            "text": "عسلامة NSJ-1008",
            "provider": "elevenlabs",
        }
    ]


def test_bad_audio_and_spent_budget_answer_with_an_error() -> None:
    outcome, events = handle(Message(audio=wav(rate=8000)), transcriber(Services()))
    assert outcome == "invalid_audio" and events[0]["type"] == "error"
    tight = transcriber(Services(), max_daily_voice_seconds=60)
    assert handle(Message(audio=wav(29)), tight)[0] == "done:elevenlabs"
    assert handle(Message(audio=wav(29)), tight)[0] == "done:elevenlabs"
    outcome, events = handle(Message(audio=wav(29)), tight)
    assert outcome == "unavailable" and events[0]["code"] == "ASSISTANT_UNAVAILABLE"


def test_too_long_recordings_are_refused() -> None:
    outcome, _ = handle(Message(audio=wav(31)), transcriber(Services()))
    assert outcome in ("invalid", "invalid_audio")


def test_misrouted_replayed_and_expired_messages_get_no_reply() -> None:
    t = transcriber(Services())
    for message in (
        Message(correlation_id=str(uuid4())),
        Message(reply_to="protected.queue"),
        Message(redelivered=True),
    ):
        outcome, events = handle(message, t)
        assert outcome in ("invalid", "redelivered") and events == []


def test_contract_providers_match_the_website() -> None:
    if not CONTRACT.exists():
        pytest.skip("website contract is available only in the combined workspace")
    contract = CONTRACT.read_text(encoding="utf-8")
    assert "provider: z.enum(['elevenlabs', 'omni'])" in contract
    assert "'nasouj.transcribe.v1'" not in contract  # the queue name lives in the transport
