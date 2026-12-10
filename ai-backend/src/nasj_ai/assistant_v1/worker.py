import asyncio
import contextlib
import json
import logging
import os
import time
from collections.abc import Awaitable, Callable
from contextlib import aclosing
from typing import Any, get_args

import aio_pika
from aio_pika.abc import AbstractIncomingMessage

from nasj_ai.assistant_v1.attachments import FileReader, unreadable_notes
from nasj_ai.assistant_v1.config import ChatSettings
from nasj_ai.assistant_v1.images import GiftArtist
from nasj_ai.assistant_v1.output import PlainTextFilter, RepetitionGuard
from nasj_ai.assistant_v1.profiles import profile_for
from nasj_ai.assistant_v1.providers import ChatProvider, budget_guard_for, make_provider
from nasj_ai.assistant_v1.schemas import ChatRequest, DoneProvider
from nasj_ai.assistant_v1.speech import SPEAK_QUEUE, Speaker, handle_speak
from nasj_ai.assistant_v1.tools import (
    KNOWN_TOOLS,
    ToolAction,
    ToolImage,
    ToolsDone,
    ToolSession,
    ToolStatus,
)
from nasj_ai.assistant_v1.voice import TRANSCRIBE_QUEUE, Transcriber, handle_transcribe

QUEUE = "nasouj.chat.v1"
QUEUE_ARGUMENTS: dict[str, Any] = {
    "x-message-ttl": 60000,
    "x-max-length": 100,
    "x-overflow": "reject-publish",
}
EventSender = Callable[[dict[str, Any]], Awaitable[None]]
ToolFactory = Callable[[ChatRequest], ToolSession | None]
DONE_PROVIDERS: tuple[str, ...] = get_args(DoneProvider)
MAX_STATUS_EVENTS = 8


def tool_session_for(
    settings: ChatSettings, request: ChatRequest, artist: GiftArtist | None = None
) -> ToolSession | None:
    """Tools only when the website sent a token and this worker knows the endpoint."""
    if not settings.tools_url or request.toolToken is None:
        return None
    allowed = profile_for(request.personas).config.tools
    if not allowed:
        return None
    return ToolSession(
        settings.tools_url,
        request.toolToken,
        allowed,
        timeout_seconds=settings.tool_timeout_seconds,
        max_calls=settings.max_tool_calls,
        artist=artist if "draw_gift_idea" in allowed else None,
    )


def done_label(provider: ChatProvider, trace: dict[str, str]) -> str:
    """The `done.provider` value; always one the website contract accepts."""
    label = trace.get("tier") or provider.name
    return label if label in DONE_PROVIDERS else "primary"


async def answer(
    request: ChatRequest,
    provider: ChatProvider,
    send: EventSender,
    timeout_seconds: float,
    tools: ToolSession | None = None,
    reader: FileReader | None = None,
) -> str:
    seq = 0
    length = 0
    statuses = 0
    shown = 0  # visible characters actually sent (after Markdown cleanup)

    async def event(kind: str, **fields: Any) -> None:
        nonlocal seq
        await send(
            {"version": 1, "requestId": str(request.requestId), "seq": seq, "type": kind, **fields}
        )
        seq += 1

    trace: dict[str, str] = {}
    clean = PlainTextFilter()
    loop = RepetitionGuard()
    remaining = min(timeout_seconds, (request.deadline - time.time() * 1000) / 1000)
    if remaining <= 0:
        return "expired"
    try:
        async with asyncio.timeout(remaining):
            if request.attachments:
                # Read the files first; their content reaches the model as data (attachments.py).
                await event("status", stage="reading")
                statuses += 1
                notes = await reader.read(request) if reader else unreadable_notes(request)
                request = request.with_file_notes(notes)
            async with aclosing(provider.stream(request, trace, tools)) as stream:
                async for text in stream:
                    if isinstance(text, ToolsDone):
                        continue
                    if isinstance(text, ToolAction):
                        # Agent mode: a card the user confirms; the website checks its shape.
                        if tools is not None:
                            await event("action", action=text.action)
                        continue
                    if isinstance(text, ToolImage):
                        # A gift idea the website stored for this user; shown above the answer.
                        if tools is not None:
                            await event("image", id=text.id)
                        continue
                    if isinstance(text, ToolStatus):
                        # Progress only; a request without a token never gets a status event.
                        if (
                            tools is not None
                            and length == 0
                            and text.tool in KNOWN_TOOLS
                            and statuses < MAX_STATUS_EVENTS
                        ):
                            statuses += 1
                            await event("status", stage="tool", tool=text.tool)
                        continue
                    length += len(text)
                    if not text or len(text) > 4096 or length > 16000 or seq >= 4095:
                        raise ValueError("Invalid provider output")
                    if visible := clean.feed(text):
                        shown += len(visible)
                        await event("delta", text=visible)
                    if loop.feed(text):
                        trace["stopped"] = "repetition"
                        break
            if rest := clean.flush():
                shown += len(rest)
                await event("delta", text=rest)
            if shown == 0:
                raise ValueError("Empty provider output")
            await event("done", provider=done_label(provider, trace))
            return "done"
    except TimeoutError:
        await event("error", code="ASSISTANT_TIMEOUT")
        return "timeout"
    except Exception:
        await event("error", code="ASSISTANT_UNAVAILABLE")
        return "unavailable"


async def handle(
    message: AbstractIncomingMessage,
    provider: ChatProvider,
    send: EventSender,
    timeout_seconds: float,
    make_tools: ToolFactory | None = None,
    reader: FileReader | None = None,
) -> str:
    # Discard malformed, expired and redelivered work. No generation replay after partial output.
    async with message.process(requeue=False):
        if message.redelivered:
            return "redelivered"
        if len(message.body) > 65536:
            return "invalid"
        try:
            request = ChatRequest.model_validate_json(message.body)
        except ValueError:
            return "invalid"
        now = time.time() * 1000
        if (
            str(request.requestId) != message.correlation_id
            or not message.reply_to
            or not message.reply_to.startswith("amq.gen-")
            or request.deadline > now + 61000
        ):
            return "invalid"
        if request.deadline <= now:
            return "expired"
        tools = make_tools(request) if make_tools else None
        return await answer(request, provider, send, timeout_seconds, tools, reader)


def sender(channel: aio_pika.abc.AbstractChannel, message: AbstractIncomingMessage) -> EventSender:
    """Publishes events to this request's private reply queue."""

    async def send(event: dict[str, Any]) -> None:
        await channel.default_exchange.publish(
            aio_pika.Message(
                json.dumps(event).encode(),
                content_type="application/json",
                correlation_id=message.correlation_id,
                expiration=60,
            ),
            routing_key=message.reply_to or "",
            mandatory=True,
            timeout=5,
        )

    return send


async def run() -> None:
    credentials = os.environ.get("CREDENTIALS_DIRECTORY")
    settings = ChatSettings(_secrets_dir=credentials) if credentials else ChatSettings()
    provider = make_provider(settings)
    # File reading needs the external vision models; tests and local fakes never read files.
    reader = (
        FileReader(settings, budget_guard_for(settings))
        if settings.provider == "openai_compatible"
        else None
    )
    # Gift idea images for buyers (draw_gift_idea); needs the NVIDIA key.
    artist = GiftArtist(settings)
    transcriber = Transcriber(
        settings,
        budget_guard_for(settings) if settings.provider == "openai_compatible" else None,
    )
    # Reading answers aloud; needs the ElevenLabs key.
    speaker = Speaker(settings)
    # Library connection errors can contain credentials. Emit only a safe top-level failure.
    logging.disable(logging.CRITICAL)
    connection = await aio_pika.connect_robust(settings.amqp_url.get_secret_value(), timeout=5)
    async with connection:
        # A broker ACK only confirms publication; a mandatory reply may still
        # have been returned because the client's exclusive queue disappeared.
        # Surface that return so disconnected requests stop consuming provider
        # capacity instead of generating the remainder into a deleted queue.
        channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
        await channel.set_qos(prefetch_count=2)
        queue = await channel.declare_queue(QUEUE, durable=False, arguments=QUEUE_ARGUMENTS)

        async def consume(message: AbstractIncomingMessage) -> None:
            try:
                outcome = await handle(
                    message,
                    provider,
                    sender(channel, message),
                    settings.provider_timeout_seconds,
                    lambda request: tool_session_for(settings, request, artist),
                    reader,
                )
            except Exception:
                # A disconnected client's reply queue has been deleted; abandon bounded work.
                outcome = "reply_failed"
            print(f"NASJ_ASSISTANT_JOB outcome={outcome}", flush=True)

        await queue.consume(consume)

        # Voice on its own channel, so a long chat answer never delays a transcript.
        voice_channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
        await voice_channel.set_qos(prefetch_count=4)
        voice_queue = await voice_channel.declare_queue(
            TRANSCRIBE_QUEUE, durable=False, arguments=QUEUE_ARGUMENTS
        )

        async def consume_voice(message: AbstractIncomingMessage) -> None:
            try:
                outcome = await handle_transcribe(
                    message, transcriber, sender(voice_channel, message)
                )
            except Exception:
                outcome = "reply_failed"
            print(f"NASJ_VOICE_JOB outcome={outcome}", flush=True)

        await voice_queue.consume(consume_voice)

        # Reading aloud on its own channel: if the broker refuses this queue (permissions not
        # updated yet), only reading aloud is off; chat and voice input keep working.
        speech_ready = False
        speak_channel = None
        try:
            speak_channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
            await speak_channel.set_qos(prefetch_count=4)
            speak_queue = await speak_channel.declare_queue(
                SPEAK_QUEUE, durable=False, arguments=QUEUE_ARGUMENTS
            )

            async def consume_speak(message: AbstractIncomingMessage) -> None:
                try:
                    outcome = await handle_speak(message, speaker, sender(speak_channel, message))
                except Exception:
                    outcome = "reply_failed"
                print(f"NASJ_SPEAK_JOB outcome={outcome}", flush=True)

            await speak_queue.consume(consume_speak)
            speech_ready = speaker.available
        except Exception:
            print("NASJ_SPEAK_QUEUE unavailable", flush=True)
            if speak_channel is not None:
                with contextlib.suppress(Exception):
                    await speak_channel.close()
        print(
            f"Nasouj worker ready (provider={provider.name}, voice={transcriber.available}, "
            f"images={artist.available}, speech={speech_ready})",
            flush=True,
        )
        await asyncio.Future[None]()


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except Exception:
        raise SystemExit(
            "Nasouj worker unavailable; check private broker/provider configuration"
        ) from None


if __name__ == "__main__":
    main()
