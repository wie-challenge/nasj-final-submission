"""Model router: try the primary model, fall back to the next one, never mix two answers.

A model is skipped when it fails *before its first text* (error, overload, timeout).
Tool progress (ToolStatus) may pass before that: it is not answer text, so the next model
can still take over. Once text has been streamed, a later failure is reported as an
error and never continued by another model. A small circuit breaker skips a model that keeps
failing, so users do not wait for a timeout we already expect.
"""

import asyncio
import time
from collections import deque
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from dataclasses import dataclass, field

from nasj_ai.assistant_v1.providers import ChatProvider, Chunk, ProviderError
from nasj_ai.assistant_v1.schemas import ChatRequest, DoneProvider
from nasj_ai.assistant_v1.tools import ToolAction, ToolImage, ToolsDone, ToolSession, ToolStatus


@dataclass
class CircuitBreaker:
    """Opens after ``threshold`` failures inside ``window`` seconds, for ``cooldown`` seconds."""

    threshold: int = 3
    window_seconds: float = 60.0
    cooldown_seconds: float = 60.0
    clock: Callable[[], float] = time.monotonic
    _failures: deque[float] = field(default_factory=deque)
    _open_until: float = 0.0

    def is_open(self) -> bool:
        return self.clock() < self._open_until

    def record_failure(self) -> None:
        now = self.clock()
        self._failures.append(now)
        while self._failures and self._failures[0] <= now - self.window_seconds:
            self._failures.popleft()
        if len(self._failures) >= self.threshold:
            self._open_until = now + self.cooldown_seconds
            self._failures.clear()

    def record_success(self) -> None:
        self._failures.clear()


@dataclass
class Tier:
    label: DoneProvider
    provider: ChatProvider
    first_token_timeout_seconds: float
    breaker: CircuitBreaker = field(default_factory=CircuitBreaker)


class ModelRouter:
    name = "router"

    def __init__(self, tiers: list[Tier], tool_round_seconds: float = 40) -> None:
        if not tiers:
            raise ValueError("ModelRouter needs at least one tier")
        self.tiers = tiers
        # While tools run (ToolStatus until ToolsDone) the wait is the tools' own budget, not
        # the model's first-token wait: a drawing took up to 56 s under load (6 Dec night).
        self.tool_round_seconds = tool_round_seconds

    async def stream(
        self,
        request: ChatRequest,
        trace: dict[str, str] | None = None,
        tools: ToolSession | None = None,
    ) -> AsyncGenerator[Chunk, None]:
        # The last tier is always tried, even with an open breaker: better a slow
        # attempt than no attempt at all.
        candidates = [t for t in self.tiers[:-1] if not t.breaker.is_open()] + self.tiers[-1:]
        for index, tier in enumerate(candidates):
            if index and tools is not None:
                tools.next_tier()
            async with aclosing(tier.provider.stream(request, trace, tools)) as stream:
                try:
                    # Each wait before the first text is bounded: by the first-token wait
                    # while the model thinks, by tool_round_seconds while tools run.
                    tools_running = False
                    while True:
                        first = await asyncio.wait_for(
                            anext(stream),
                            timeout=self.tool_round_seconds
                            if tools_running
                            else tier.first_token_timeout_seconds,
                        )
                        if not isinstance(first, ToolStatus | ToolImage | ToolAction | ToolsDone):
                            break
                        if isinstance(first, ToolStatus):
                            tools_running = True
                        elif isinstance(first, ToolsDone):
                            tools_running = False
                        yield first
                except (ProviderError, TimeoutError, StopAsyncIteration):
                    # StopAsyncIteration: the model ended without any text.
                    tier.breaker.record_failure()
                    if trace is not None:
                        trace.setdefault("failed", "")
                        trace["failed"] += f"{tier.label},"
                    continue
                tier.breaker.record_success()
                if trace is not None:
                    trace["tier"] = tier.label
                yield first
                async for text in stream:
                    yield text
                return
        raise ProviderError()
