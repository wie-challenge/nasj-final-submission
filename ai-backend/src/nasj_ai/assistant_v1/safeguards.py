"""Privacy minimization and crash-consistent, reservation-based budget/spend safeguards."""

import asyncio
import datetime
import fcntl
import json
import os
import re
import tempfile
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_TOKEN_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{16,}|nvapi-[A-Za-z0-9_-]{16,}"
    r"|gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{20,})\b"
)
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{6,}\d)(?!\w)")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def redact_secrets_and_emails(text: str) -> str:
    """Like redact_sensitive_text, but keeps digit runs (amounts, invoice numbers)."""
    cleaned = _CONTROL_RE.sub("", text).strip()
    sanitized = _JWT_RE.sub("[REDACTED_SECRET]", cleaned)
    sanitized = _TOKEN_RE.sub("[REDACTED_SECRET]", sanitized)
    return _EMAIL_RE.sub("[REDACTED_EMAIL]", sanitized)


def redact_sensitive_text(text: str) -> str:
    """Minimize and strip obvious PII/secrets before external egress (defense-in-depth)."""
    cleaned = _CONTROL_RE.sub("", text).strip()
    sanitized = _JWT_RE.sub("[REDACTED_SECRET]", cleaned)
    sanitized = _TOKEN_RE.sub("[REDACTED_SECRET]", sanitized)
    sanitized = _EMAIL_RE.sub("[REDACTED_EMAIL]", sanitized)
    sanitized = _PHONE_RE.sub("[REDACTED_PHONE]", sanitized)
    return sanitized


class BudgetExceededError(Exception):
    """Raised when request-rate, token/character, spend budget, or state integrity fails."""


@dataclass(frozen=True)
class Reservation:
    reservation_id: str
    reserved_cost_usd: float
    reserved_output_chars: int
    prompt_bytes: int
    max_output_tokens: int


@dataclass(frozen=True)
class UsageRecord:
    prompt_tokens: int
    completion_tokens: int
    output_chars: int
    cost_usd: float
    estimated: bool


class BudgetGuard:
    """Cross-process locked, crash-consistent reservation-based quota and spend guard.

    Every in-flight reservation and every request timestamp of the last minute is
    persisted in the shared state file under an exclusive ``flock``. Separate
    worker processes therefore see each other's in-flight requests, so daily
    and per-minute limits hold across processes. Reservations expire after
    ``reservation_ttl_seconds`` so a crashed process cannot block the budget.
    """

    def __init__(
        self,
        *,
        max_requests_per_minute: int,
        max_requests_per_day: int,
        max_daily_output_chars: int,
        max_daily_spend_usd: float = 0.0,
        input_cost_per_1m_tokens_usd: float = 0.0,
        output_cost_per_1m_tokens_usd: float = 0.0,
        state_path: Path | None = None,
        clock: Callable[[], float] = time.time,
        wall_clock: Callable[[], datetime.date] | None = None,
        reservation_ttl_seconds: float = 120.0,
    ) -> None:
        self._max_rpm = max_requests_per_minute
        self._max_rpd = max_requests_per_day
        self._max_daily_chars = max_daily_output_chars
        self._max_daily_spend_usd = max_daily_spend_usd
        self._input_rate = input_cost_per_1m_tokens_usd
        self._output_rate = output_cost_per_1m_tokens_usd
        self._state_path = state_path
        self._clock = clock
        self._wall_clock = wall_clock or (lambda: datetime.datetime.now(datetime.UTC).date())
        self._reservation_ttl = reservation_ttl_seconds
        self._lock = asyncio.Lock()
        self._minute_requests: deque[float] = deque()
        self._current_day: str = self._wall_clock().isoformat()
        self._day_requests: int = 0
        self._day_chars: int = 0
        self._day_prompt_tokens: int = 0
        self._day_completion_tokens: int = 0
        self._day_spend_usd: float = 0.0
        # reservation id -> (reserved cost USD, reserved output chars, expires at)
        self._reservations: dict[str, tuple[float, int, float]] = {}

    @property
    def _reserved_requests(self) -> int:
        return len(self._reservations)

    @property
    def _reserved_chars(self) -> int:
        return sum(chars for _, chars, _ in self._reservations.values())

    @property
    def _reserved_spend_usd(self) -> float:
        return sum(cost for cost, _, _ in self._reservations.values())

    @contextmanager
    def _file_lock(self) -> Iterator[None]:
        if self._state_path is None:
            yield
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self._state_path.with_suffix(".lock")
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def _reset_day(self, today: str) -> None:
        self._current_day = today
        self._day_requests = 0
        self._day_chars = 0
        self._day_prompt_tokens = 0
        self._day_completion_tokens = 0
        self._day_spend_usd = 0.0
        self._reservations = {}

    def _roll_day_if_needed(self) -> None:
        today = self._wall_clock().isoformat()
        if today != self._current_day:
            self._reset_day(today)

    def _prune(self, now: float) -> None:
        minute_cutoff = now - 60.0
        while self._minute_requests and self._minute_requests[0] <= minute_cutoff:
            self._minute_requests.popleft()
        self._reservations = {
            rid: value for rid, value in self._reservations.items() if value[2] > now
        }

    def _load_state_locked(self) -> None:
        if self._state_path is None or not self._state_path.exists():
            return
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Quota state must be a JSON object")
            today = self._wall_clock().isoformat()
            if data.get("date") != today:
                self._reset_day(today)
                return
            reqs = int(data["requests"])
            chars = int(data["output_chars"])
            p_tok = int(data["prompt_tokens"])
            c_tok = int(data["completion_tokens"])
            spend = float(data["spend_usd"])
            if min(reqs, chars, p_tok, c_tok) < 0 or spend < 0.0:
                raise ValueError("Negative quota values")
            recent_raw = data.get("recent", [])
            reservations_raw = data.get("reservations", {})
            if not isinstance(recent_raw, list) or not isinstance(reservations_raw, dict):
                raise ValueError("Invalid in-flight state")
            recent = sorted(float(t) for t in recent_raw)
            reservations: dict[str, tuple[float, int, float]] = {}
            for rid, value in reservations_raw.items():
                if not isinstance(rid, str) or not isinstance(value, list) or len(value) != 3:
                    raise ValueError("Invalid reservation")
                cost, res_chars, expires = float(value[0]), int(value[1]), float(value[2])
                if cost < 0.0 or res_chars < 0:
                    raise ValueError("Negative reservation")
                reservations[rid] = (cost, res_chars, expires)
            self._current_day = today
            self._day_requests = reqs
            self._day_chars = chars
            self._day_prompt_tokens = p_tok
            self._day_completion_tokens = c_tok
            self._day_spend_usd = spend
            self._minute_requests = deque(recent)
            self._reservations = reservations
        except (OSError, ValueError, KeyError, TypeError) as err:
            # Fail closed on corrupted state: quarantine for audit and refuse new spend.
            corrupt_path = self._state_path.with_suffix(f".corrupt.{int(time.time())}")
            try:
                os.replace(self._state_path, corrupt_path)
            except OSError:
                pass
            raise BudgetExceededError("quota_state_corrupted") from err

    def _save_state_locked(self) -> None:
        if self._state_path is None:
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "date": self._current_day,
            "requests": self._day_requests,
            "output_chars": self._day_chars,
            "prompt_tokens": self._day_prompt_tokens,
            "completion_tokens": self._day_completion_tokens,
            "spend_usd": round(self._day_spend_usd, 8),
            "recent": list(self._minute_requests),
            "reservations": {rid: list(value) for rid, value in self._reservations.items()},
        }
        fd, tmp = tempfile.mkstemp(dir=self._state_path.parent, prefix=".quota-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self._state_path)
        except Exception:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    async def reserve_request(
        self, *, prompt_bytes: int = 0, max_output_tokens: int = 512
    ) -> Reservation:
        """Reserve worst-case expenditure before sending an external provider request."""
        # Guaranteed conservative upper bound: 1 UTF-8 byte >= 1 token in BPE,
        # and completion cannot exceed max_output_tokens.
        max_cost_usd = (
            max(1, prompt_bytes) * self._input_rate + max(0, max_output_tokens) * self._output_rate
        ) / 1_000_000.0
        max_chars_reserve = max(0, max_output_tokens) * 4

        async with self._lock:
            with self._file_lock():
                self._load_state_locked()
                self._roll_day_if_needed()
                now = self._clock()
                self._prune(now)
                if len(self._minute_requests) >= self._max_rpm:
                    raise BudgetExceededError("per_minute_request_limit")
                if self._day_requests + self._reserved_requests >= self._max_rpd:
                    raise BudgetExceededError("daily_request_limit")
                if self._day_chars >= self._max_daily_chars:
                    raise BudgetExceededError("daily_output_budget_limit")
                if (
                    self._max_daily_spend_usd > 0
                    and self._day_spend_usd + self._reserved_spend_usd + max_cost_usd
                    > self._max_daily_spend_usd
                ):
                    raise BudgetExceededError("daily_spend_limit")
                reservation_id = str(uuid4())
                self._minute_requests.append(now)
                self._reservations[reservation_id] = (
                    max_cost_usd,
                    max_chars_reserve,
                    now + self._reservation_ttl,
                )
                self._save_state_locked()
                return Reservation(
                    reservation_id=reservation_id,
                    reserved_cost_usd=max_cost_usd,
                    reserved_output_chars=max_chars_reserve,
                    prompt_bytes=max(1, prompt_bytes),
                    max_output_tokens=max(0, max_output_tokens),
                )

    async def reconcile_usage(
        self,
        reservation: Reservation,
        *,
        output_chars: int,
        output_bytes: int,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
    ) -> UsageRecord:
        """Release reservation and commit actual (or guaranteed-conservative) usage."""
        estimated = prompt_tokens is None or completion_tokens is None
        # When provider usage metadata is missing, bound by UTF-8 byte count (<= 1 token/byte).
        p_tokens = (
            prompt_tokens
            if prompt_tokens is not None and prompt_tokens >= 0
            else reservation.prompt_bytes
        )
        c_tokens = (
            completion_tokens
            if completion_tokens is not None and completion_tokens >= 0
            else (
                min(reservation.max_output_tokens, max(0, output_bytes)) if output_bytes > 0 else 0
            )
        )
        cost_usd = (p_tokens * self._input_rate + c_tokens * self._output_rate) / 1_000_000.0
        async with self._lock:
            with self._file_lock():
                self._load_state_locked()
                self._roll_day_if_needed()
                self._prune(self._clock())
                self._reservations.pop(reservation.reservation_id, None)
                self._day_requests += 1
                self._day_chars += max(0, output_chars)
                self._day_prompt_tokens += p_tokens
                self._day_completion_tokens += c_tokens
                self._day_spend_usd += cost_usd
                self._save_state_locked()
        return UsageRecord(
            prompt_tokens=p_tokens,
            completion_tokens=c_tokens,
            output_chars=max(0, output_chars),
            cost_usd=cost_usd,
            estimated=estimated,
        )
