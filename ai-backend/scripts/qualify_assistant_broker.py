"""Synthetic qualification. Run only inside the disposable NASJ guest."""

import argparse
import asyncio
import json
import secrets
import socket
import time
from pathlib import Path
from uuid import uuid4

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractConnection
from aio_pika.exceptions import AMQPError, DeliveryError

QUEUE = "nasouj.chat.v1"


async def exchange(
    channel: AbstractChannel,
    queue: str,
    language: str,
    *,
    expired: bool = False,
    wrong_id: bool = False,
) -> list[dict[str, object]]:
    request_id = str(uuid4())
    reply = await channel.declare_queue("", exclusive=True, auto_delete=True)
    body = {
        "version": 1,
        "requestId": request_id,
        "deadline": int(time.time() * 1000) + (-1000 if expired else 4000),
        "personas": ["BUYER_REPRESENTATIVE"],
        "chat": {"language": language, "messages": [{"role": "user", "content": "Synthetic"}]},
    }
    await channel.default_exchange.publish(
        aio_pika.Message(
            json.dumps(body).encode(),
            correlation_id=str(uuid4()) if wrong_id else request_id,
            reply_to=reply.name,
            expiration=5,
        ),
        queue,
        mandatory=True,
    )
    events: list[dict[str, object]] = []
    try:
        async with asyncio.timeout(0.8 if expired or wrong_id else 5), reply.iterator() as iterator:
            async for message in iterator:
                event = json.loads(message.body)
                assert message.correlation_id == request_id and event["requestId"] == request_id
                assert event["seq"] == len(events)
                events.append(event)
                await message.ack()
                if event["type"] != "delta":
                    break
    except TimeoutError:
        assert expired or wrong_id, events
        assert not events
        return []
    finally:
        await reply.delete()
    assert not expired and not wrong_id
    assert events[0]["type"] == "delta" and events[-1]["type"] == "done", events
    return events


async def connect(passwords: dict[str, str], user: str, vhost: str) -> AbstractConnection:
    return await aio_pika.connect(
        f"amqp://{user}:{passwords[user]}@127.0.0.1:5672/{vhost}", timeout=3
    )


async def main(passwords: dict[str, str], mode: str, seconds: int) -> None:
    if mode == "contract":
        for user, vhost in (("website_api", "nasj-existing"), ("legacy_client", "nasj-website")):
            try:
                connection = await connect(passwords, user, vhost)
            except AMQPError:
                continue
            await connection.close()
            raise AssertionError("Cross-vhost access unexpectedly succeeded")
        async with await connect(passwords, "legacy_client", "nasj-existing") as legacy:
            channel = await legacy.channel(on_return_raises=True)
            await channel.default_exchange.publish(
                aio_pika.Message(b"synthetic", expiration=5), "nasouj.chat.requests", mandatory=True
            )
            try:
                await channel.default_exchange.publish(
                    aio_pika.Message(b"synthetic"), QUEUE, mandatory=True
                )
            except DeliveryError:
                pass
            else:
                raise AssertionError("Website queue is routable on legacy virtual host")
    async with await connect(passwords, "website_api", "nasj-website") as api:
        async with api.channel(on_return_raises=True) as channel:
            if mode == "saturation":
                for index in range(101):
                    try:
                        await channel.default_exchange.publish(
                            aio_pika.Message(secrets.token_bytes(8), expiration=30),
                            QUEUE,
                            mandatory=True,
                        )
                    except DeliveryError:
                        assert index == 100
                        print("Queue saturation rejected message 101")
                        return
                raise AssertionError("Queue did not enforce its capacity")
            if mode == "contract":
                languages = ("en", "fr", "ar")
                answers = await asyncio.gather(*(exchange(channel, QUEUE, x) for x in languages))
                prefixes = ("[Test provider]", "[Fournisseur de test]", "[مزود تجريبي]")
                for events, prefix in zip(answers, prefixes, strict=True):
                    reply = "".join(str(event["text"]) for event in events[:-1])
                    assert reply.startswith(prefix), reply
                await exchange(channel, QUEUE, "en", expired=True)
                await exchange(channel, QUEUE, "en", wrong_id=True)
                print(
                    "Cross-vhost denial, queue isolation, multilingual streaming and expiry passed"
                )
                return
            stop = time.monotonic() + seconds

            async def load(language: str) -> list[float]:
                latencies = []
                while time.monotonic() < stop:
                    started = time.monotonic()
                    await exchange(channel, QUEUE, language)
                    latencies.append(time.monotonic() - started)
                    await asyncio.sleep(0.2)
                return latencies

            measurements = sorted(
                value for group in await asyncio.gather(load("en"), load("ar")) for value in group
            )
            print(
                json.dumps(
                    {
                        "requests": len(measurements),
                        "assistant_p50_ms": round(measurements[len(measurements) // 2] * 1000, 2),
                        "assistant_p95_ms": round(
                            measurements[int((len(measurements) - 1) * 0.95)] * 1000, 2
                        ),
                        "assistant_p99_ms": round(
                            measurements[int((len(measurements) - 1) * 0.99)] * 1000, 2
                        ),
                    }
                )
            )


if __name__ == "__main__":
    if socket.gethostname() != "nasj-staging":
        raise SystemExit("Use the disposable NASJ staging guest")
    parser = argparse.ArgumentParser()
    parser.add_argument("credentials", type=Path)
    parser.add_argument("mode", choices=("contract", "saturation", "load"))
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    asyncio.run(main(json.loads(args.credentials.read_text()), args.mode, args.seconds))
