"""Voice output: text cleanup, ElevenLabs call, cache, daily cap, error reasons, queue handling."""

import asyncio
import base64
import json
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest

from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.speech import (
    MAX_AUDIO_BYTES,
    Speaker,
    SpeechCache,
    SpeechError,
    handle_speak,
    speakable,
)

CONTRACT = Path(__file__).parents[3] / "website" / "packages" / "contracts" / "src" / "assistant.ts"
MP3 = b"ID3" + b"\x00" * 500


def settings(**overrides: Any) -> ChatSettings:
    payload: dict[str, Any] = {
        "amqp_url": "amqp://unused:unused@localhost/",
        "elevenlabs_api_key": "eleven-test-key-1234567890",
    }
    payload.update(overrides)
    return ChatSettings.model_validate(payload)


class ElevenLabs:
    """Answers like the text-to-speech endpoint; `error` makes it fail like ElevenLabs does."""

    def __init__(self, error: tuple[int, dict[str, Any]] | None = None, audio: bytes = MP3):
        self.error = error
        self.audio = audio
        self.seen: list[httpx.Request] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.seen.append(req)
        if self.error:
            return httpx.Response(self.error[0], json=self.error[1])
        return httpx.Response(200, content=self.audio, headers={"Content-Type": "audio/mpeg"})


def speaker(service: ElevenLabs, **overrides: Any) -> Speaker:
    return Speaker(settings(**overrides), transport=httpx.MockTransport(service))


def test_answers_are_cleaned_before_they_are_read() -> None:
    assert speakable("**Hello** see https://nasj.tn/x‏ now") == "Hello see now"
    assert speakable("# عسلامة\n\n- خطوة 1") == "عسلامة - خطوة 1"
    assert len(speakable("a" * 5000)) == 1500


def test_elevenlabs_gets_the_voice_model_and_small_mp3_format() -> None:
    service = ElevenLabs()
    audio, cached = asyncio.run(speaker(service).speak("عسلامة **نسوج**"))
    assert audio == MP3 and not cached
    (req,) = service.seen
    assert req.url.host == "api.elevenlabs.io"
    assert req.url.path == "/v1/text-to-speech/EXAVITQu4vr4xnSDxMaL"
    assert req.url.params["output_format"] == "mp3_22050_32"
    assert req.headers["xi-api-key"] == "eleven-test-key-1234567890"
    assert json.loads(req.content) == {"text": "عسلامة نسوج", "model_id": "eleven_flash_v2_5"}


def test_the_same_text_is_served_from_the_cache_without_spending() -> None:
    service = ElevenLabs()
    s = speaker(service, max_daily_speech_chars=100)
    asyncio.run(s.speak("x" * 60))
    audio, cached = asyncio.run(s.speak("x" * 60))
    assert cached and audio == MP3 and len(service.seen) == 1
    assert s.budget.used == 60


def test_the_daily_cap_stops_new_text_but_not_cached_text() -> None:
    s = speaker(ElevenLabs(), max_daily_speech_chars=100)
    asyncio.run(s.speak("a" * 80))
    with pytest.raises(SpeechError) as error:
        asyncio.run(s.speak("b" * 30))
    assert error.value.reason == "daily_cap"
    assert asyncio.run(s.speak("a" * 80))[1]


def test_the_cache_is_bounded_by_entries_and_bytes() -> None:
    cache = SpeechCache(entries=2, max_bytes=10)
    cache.put("a", b"1234")
    cache.put("b", b"1234")
    cache.get("a")  # a is now the most recent
    cache.put("c", b"1234")
    assert set(cache.items) == {"a", "c"} and cache.size == 8
    cache.put("d", b"12345678")
    assert set(cache.items) == {"d"} and cache.size == 8


def test_failures_carry_elevenlabs_own_reason_for_the_log() -> None:
    quota = (401, {"detail": {"code": "quota_exceeded", "message": "0 credits"}})
    for error, reason in ((quota, "quota_exceeded"), ((500, {}), "http_500")):
        with pytest.raises(SpeechError) as raised:
            asyncio.run(speaker(ElevenLabs(error=error)).speak("hello"))
        assert raised.value.reason == reason
    with pytest.raises(SpeechError) as raised:
        asyncio.run(speaker(ElevenLabs(audio=b"x" * (MAX_AUDIO_BYTES + 1))).speak("hello"))
    assert raised.value.reason == "bad_audio"


def test_no_key_means_no_speech() -> None:
    s = Speaker(settings(elevenlabs_api_key=None))
    assert not s.available
    with pytest.raises(SpeechError) as raised:
        asyncio.run(s.speak("hello"))
    assert raised.value.reason == "no_key"


# --- Queue handling ---------------------------------------------------------------------------


class Process:
    async def __aenter__(self) -> None:
        pass

    async def __aexit__(self, *args: Any) -> None:
        pass


class Message:
    def __init__(self, text: str = "عسلامة", **overrides: Any) -> None:
        request_id = str(uuid4())
        deadline = overrides.pop("deadline", int(time.time() * 1000) + 20000)
        self.body = json.dumps(
            {"version": 1, "requestId": request_id, "deadline": deadline, "text": text}
        ).encode()
        self.correlation_id = request_id
        self.reply_to = "amq.gen-test"
        self.redelivered = False
        self.__dict__.update(overrides)

    def process(self, **kwargs: Any) -> Process:
        return Process()


def handle(message: Message, s: Speaker) -> tuple[str, list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []

    async def send(event: dict[str, Any]) -> None:
        events.append(event)

    outcome = asyncio.run(handle_speak(message, s, send))  # type: ignore[arg-type]
    return outcome, events


def test_one_text_gives_one_speech_event() -> None:
    message = Message()
    outcome, events = handle(message, speaker(ElevenLabs()))
    assert outcome == "done:elevenlabs"
    assert events == [
        {
            "version": 1,
            "requestId": message.correlation_id,
            "seq": 0,
            "type": "speech",
            "audio": base64.b64encode(MP3).decode(),
            "format": "mp3",
        }
    ]


def test_a_provider_failure_is_logged_with_its_reason_and_answered_generically() -> None:
    quota = (401, {"detail": {"code": "quota_exceeded"}})
    outcome, events = handle(Message(), speaker(ElevenLabs(error=quota)))
    assert outcome == "error:quota_exceeded"
    assert events[0]["type"] == "error" and events[0]["code"] == "ASSISTANT_UNAVAILABLE"
    assert "quota" not in json.dumps(events)


def test_bad_misrouted_replayed_and_expired_messages_get_no_reply() -> None:
    s = speaker(ElevenLabs())
    for message in (
        Message(text=""),
        Message(text="x" * 1501),
        Message(correlation_id=str(uuid4())),
        Message(reply_to="protected.queue"),
        Message(redelivered=True),
        Message(deadline=int(time.time() * 1000) + 120000),
    ):
        outcome, events = handle(message, s)
        assert outcome in ("invalid", "redelivered") and events == []
    outcome, events = handle(Message(deadline=int(time.time() * 1000) - 1), s)
    assert outcome == "expired" and events == []


def test_contract_matches_the_website() -> None:
    if not CONTRACT.exists():
        pytest.skip("website contract is available only in the combined workspace")
    contract = CONTRACT.read_text(encoding="utf-8")
    assert "ASSISTANT_MAX_SPEAK_CHARS = 1500" in contract
    assert "type: z.literal('speech')" in contract
    assert "format: z.literal('mp3')" in contract
