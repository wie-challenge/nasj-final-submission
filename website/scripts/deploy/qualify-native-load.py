#!/usr/bin/env python3
"""Reproducible HTTP/API/assistant load for the isolated NASJ qualification guest.

Input JSON is a list of {"email": ..., "password": ...} disposable accounts.
Each virtual user logs in once, then repeatedly requests the public website,
authenticated /me and /me/responsibilities, and (at the configured ratio) the
real NDJSON assistant endpoint. Each request is emitted as one JSONL record.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import http.cookiejar
import json
import os
import queue
import random
import re
import select
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path


def assistant_actor_indices(account_count: int, assistant_concurrency: int) -> list[int]:
    """Select distinct synthetic actors for simultaneous assistant streams."""
    if account_count < 0 or assistant_concurrency < 0:
        raise ValueError("account count and assistant concurrency must be nonnegative")
    indices = list(range(1, min(account_count, assistant_concurrency + 1)))
    if len(indices) < assistant_concurrency:
        raise ValueError("not enough distinct synthetic accounts for assistant concurrency")
    return indices


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    pos = (len(values) - 1) * p
    low = int(pos)
    high = min(low + 1, len(values) - 1)
    return round(values[low] + (values[high] - values[low]) * (pos - low), 2)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--origin-url", help="browser Origin; defaults to base-url")
    parser.add_argument("--accounts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--duration-seconds", type=float, default=60)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--assistant-every", type=int, default=0, help="one assistant stream every N request cycles; 0 disables")
    parser.add_argument("--assistant-concurrency", type=int, default=1)
    parser.add_argument("--think-time-ms", type=int, default=250)
    parser.add_argument("--seed", type=int, default=2703)
    parser.add_argument("--target-rps", type=float, default=0, help="closed-loop request-start rate cap")
    parser.add_argument("--rate-matched", action="store_true", help="offer a deterministic open-loop arrival rate with bounded queues")
    parser.add_argument("--offered-rps", type=float, default=0, help="total scheduled request rate for --rate-matched")
    parser.add_argument("--assistant-offered-rps", type=float, default=0.5, help="assistant share of the total offered rate")
    parser.add_argument("--queue-capacity", type=int, default=500)
    parser.add_argument("--request-deadline-seconds", type=float, default=65)
    parser.add_argument("--drain-deadline-seconds", type=float, default=70)
    args = parser.parse_args()
    if args.duration_seconds <= 0 or args.concurrency <= 0 or args.assistant_every < 0 or args.assistant_concurrency <= 0 or args.think_time_ms < 0 or args.target_rps < 0 or args.offered_rps < 0 or args.assistant_offered_rps < 0 or args.queue_capacity <= 0 or args.request_deadline_seconds <= 0 or args.drain_deadline_seconds <= 0:
        parser.error("duration/concurrency must be positive and assistant-every nonnegative")
    if args.rate_matched and (args.offered_rps <= 0 or args.target_rps > 0 or (args.assistant_every and not 0 < args.assistant_offered_rps < args.offered_rps)):
        parser.error("rate-matched mode needs offered-rps, no target-rps cap, and assistant offered rate below total rate")
    if not args.rate_matched and args.offered_rps:
        parser.error("offered-rps requires --rate-matched")
    accounts = json.loads(args.accounts.read_text())
    if not accounts:
        parser.error("at least one disposable account is required")
    base = args.base_url.rstrip("/")
    origin = args.origin_url or base
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _signum, _frame: stop.set())
    end = time.monotonic() + args.duration_seconds
    guard = threading.Lock()
    children_lock = threading.Lock()
    active_children: set[subprocess.Popen] = set()
    child_local = threading.local()
    pace_lock = threading.Lock()
    next_request_at = time.monotonic()
    rows: list[dict] = []
    assistant_markers: dict[str, int] = {}
    cycle = 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    partial_path = args.output.with_name(args.output.name + ".partial")
    status_path = args.output.with_name(args.output.name + ".status.json")
    if args.output.exists() or status_path.exists():
        parser.error("refusing to overwrite existing trial output")
    partial = partial_path.open("x", buffering=1)

    def write_status(value: str) -> None:
        temporary = status_path.with_name(status_path.name + ".tmp")
        temporary.write_text(value)
        os.replace(temporary, status_path)

    write_status(json.dumps({"state": "incomplete", "completed": 0}) + "\n")

    def append_row(row: dict) -> None:
        # Caller holds guard. Never persist cookies, tokens, response JSON or text.
        safe = {key: value for key, value in row.items() if key not in ("set_cookies", "response_json", "assistant_text")}
        body = row.get("assistant_text", "")
        if row.get("op", "").endswith("/assistant/chat"):
            safe["assistant_text_sha256"] = hashlib.sha256(body.encode()).hexdigest()
            safe["assistant_text_length"] = len(body)
        partial.write(json.dumps({"ts": time.time(), **safe}, sort_keys=True) + "\n")
        rows.append(row)
        if len(rows) % 100 == 0:
            write_status(json.dumps({"state": "incomplete", "completed": len(rows), "checkpoint_epoch": time.time()}) + "\n")

    def pace_request(deadline: float) -> None:
        nonlocal next_request_at
        if args.target_rps <= 0:
            return
        with pace_lock:
            scheduled = max(next_request_at, time.monotonic())
            next_request_at = scheduled + 1 / args.target_rps
        delay = scheduled - time.monotonic()
        if delay > 0:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or stop.wait(min(delay, remaining)):
                raise InterruptedError("request cancelled") if stop.is_set() else TimeoutError("request pacing deadline exceeded")
            if delay > remaining:
                raise TimeoutError("request pacing deadline exceeded")

    def request(opener, method: str, path: str, body=None, headers: dict | None = None, deadline_monotonic: float | None = None) -> dict:
        # The child owns DNS, connect, TLS, writes, headers and all response
        # reads. Killing it bounds blocking operations that socket inactivity
        # timeouts cannot bound (for example a trickling HTTP header).
        del opener
        started = time.monotonic()
        started_epoch = time.time()
        deadline = deadline_monotonic if deadline_monotonic is not None else started + args.request_deadline_seconds
        result = {"status": 0, "first_token_ms": None, "ndjson_events": [], "assistant_text": "", "request_ids": [], "response_json": None, "set_cookies": [], "error": None}
        child = None
        healthy = False
        try:
            pace_request(deadline)
            remaining = deadline - time.monotonic()
            if stop.is_set():
                raise InterruptedError("request cancelled")
            if remaining <= 0:
                raise TimeoutError("request deadline exceeded before connection")
            spec = {"ping": True} if path == "__qualification_worker_ping__" else {"url": base + path, "method": method, "body": body, "headers": {"Origin": origin, "Content-Type": "application/json", "Accept": "application/json", **(headers or {})}, "timeout": remaining, "assistant": path.endswith("/assistant/chat"), "api": path.startswith("/api/")}
            payload = (json.dumps(spec) + "\n").encode()
            child = getattr(child_local, "child", None)
            if child is None or child.poll() is not None:
                with children_lock:
                    if stop.is_set():
                        raise InterruptedError("request cancelled")
                    child = subprocess.Popen([sys.executable, str(Path(__file__).with_name("qualify_http_request.py")), str(os.getpid())], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
                    os.set_blocking(child.stdin.fileno(), False)
                    os.set_blocking(child.stdout.fileno(), False)
                    active_children.add(child)
                    child_local.child = child
            sent = 0
            output = bytearray()
            while sent < len(payload) or b"\n" not in output:
                if stop.is_set():
                    raise InterruptedError("request cancelled")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("absolute request deadline exceeded")
                readable, writable, _ = select.select([child.stdout] if sent == len(payload) else [], [child.stdin] if sent < len(payload) else [], [], min(0.1, remaining))
                if writable:
                    sent += os.write(child.stdin.fileno(), payload[sent:])
                if readable:
                    chunk = os.read(child.stdout.fileno(), 65536)
                    if not chunk:
                        raise RuntimeError("isolated request process exited")
                    output.extend(chunk)
                    if len(output) > 8 * 1024 * 1024:
                        raise ValueError("isolated response exceeds limit")
            if stop.is_set():
                raise InterruptedError("request cancelled")
            result = json.loads(output)
            healthy = True
        except (OSError, ValueError, RuntimeError, TimeoutError, InterruptedError) as exc:
            result["error"] = "InterruptedError" if stop.is_set() else type(exc).__name__
        finally:
            if child is not None and not healthy:
                if child.poll() is None:
                    try:
                        child.kill()
                    except ProcessLookupError:
                        pass
                try:
                    child.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    pass  # Supervisor shutdown must not wait indefinitely for a child.
                with children_lock:
                    active_children.discard(child)
                child_local.child = None
        elapsed = (time.monotonic() - started) * 1000
        response_json = result.get("response_json")
        api_error_code = response_json.get("code") if isinstance(response_json, dict) and result["status"] >= 400 else None
        if not isinstance(api_error_code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", api_error_code):
            api_error_code = None
        return {"op": path, **result, "started_epoch": started_epoch, "started_monotonic": started, "finished_epoch": time.time(), "finished_monotonic": time.monotonic(), "latency_ms": round(elapsed, 2), "api_error_code": api_error_code}

    def run_rate_matched() -> tuple[float, float, dict]:
        user_sessions = []
        assistant_sessions = []

        def authenticate(account_index: int) -> dict:
            account = accounts[account_index % len(accounts)]
            jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
            login = request(opener, "POST", "/api/auth/sign-in/email", {"email": account["email"], "password": account["password"]})
            if login["status"] != 200:
                raise RuntimeError(f"synthetic account {account_index} login failed with HTTP {login['status']}")
            cookie = "; ".join(login["set_cookies"])
            me = request(opener, "GET", "/api/v1/me", headers={"Cookie": cookie})
            csrf = (me.get("response_json") or {}).get("csrfToken")
            if me["status"] != 200 or not csrf:
                raise RuntimeError(f"synthetic account session setup failed with HTTP {me['status']}")
            return {"cookie": cookie, "csrf": csrf, "index": account_index}

        for index in range(args.concurrency):
            user_sessions.append(authenticate(index))
        if args.assistant_every:
            # Keep assistant traffic on distinct actors so the application's
            # one-active-stream-per-actor guard is part of a realistic workload.
            # Reuse authenticated sessions where possible to conserve login budget.
            try:
                assistant_indices = assistant_actor_indices(len(accounts), args.assistant_concurrency)
            except ValueError as error:
                raise RuntimeError(str(error)) from error
            for index in assistant_indices:
                assistant_sessions.append(dict(user_sessions[index]) if index < len(user_sessions) else authenticate(index))

        public_queue: queue.Queue = queue.Queue(maxsize=args.queue_capacity)
        user_queue: queue.Queue = queue.Queue(maxsize=args.queue_capacity)
        assistant_queue: queue.Queue = queue.Queue(maxsize=args.queue_capacity)
        session_locks = [threading.Lock() for _ in user_sessions]
        # A shared assistant queue may dispatch two requests for the same actor
        # to different threads when an earlier stream is slow. Serialize by
        # actor, not by worker, so the workload respects the API's guard.
        assistant_locks = {session["index"]: threading.Lock() for session in assistant_sessions}
        counters = {"user_offered": 0, "user_accepted": 0, "user_dropped": 0, "user_queue_peak": 0, "assistant_offered": 0, "assistant_accepted": 0, "assistant_dropped": 0, "assistant_queue_peak": 0}
        metrics_lock = threading.Lock()
        # Tracks every accepted offer, including work currently inside a socket
        # call. The shutdown path settles the ledger before exiting.
        pending: dict[tuple[str, int], dict] = {}
        worker_count = 2 * len(user_sessions) + len(assistant_sessions)
        warmup = threading.Barrier(worker_count + 1)
        warmup_errors: list[str] = []

        def worker(work_queue: queue.Queue, assistant: bool) -> None:
            try:
                warm = request(None, "GET", "__qualification_worker_ping__")
                if warm["status"] != 200 or warm["error"]:
                    with metrics_lock:
                        warmup_errors.append(warm["error"] or "worker ping failed")
            except Exception as exc:
                with metrics_lock:
                    warmup_errors.append(type(exc).__name__)
            try:
                warmup.wait(timeout=args.request_deadline_seconds + 2)
            except threading.BrokenBarrierError:
                return
            if stop.is_set() or warmup_errors:
                return
            while True:
                try:
                    task = work_queue.get(timeout=0.1)
                except queue.Empty:
                    if stop.is_set():
                        return
                    continue
                try:
                    if task is None:
                        return
                    session, path, body, headers, user_index, offer_epoch, offer_sequence, offer_monotonic = task
                    opener = urllib.request.build_opener()
                    try:
                        deadline = offer_monotonic + args.request_deadline_seconds
                        lock = None if path == "/" else assistant_locks[user_index] if assistant else session_locks[user_index]
                        acquired = lock is None
                        while not acquired:
                            if stop.is_set():
                                raise InterruptedError("request cancelled while waiting for actor")
                            remaining = deadline - time.monotonic()
                            if remaining <= 0:
                                raise TimeoutError("actor queue deadline exceeded")
                            acquired = lock.acquire(timeout=min(0.1, remaining))
                        try:
                            row = request(opener, "POST" if assistant else "GET", path, body, headers, deadline)
                        finally:
                            if lock is not None:
                                lock.release()
                    except Exception as exc:
                        now = time.time()
                        row = {"op": path, "status": 0, "started_epoch": now, "started_monotonic": time.monotonic(), "finished_epoch": now, "finished_monotonic": time.monotonic(), "latency_ms": 0, "first_token_ms": None, "ndjson_events": [], "assistant_text": "", "request_ids": [], "set_cookies": [], "response_json": None, "api_error_code": None, "error": type(exc).__name__}
                    row.update({"user_index": user_index, "offer_epoch": offer_epoch, "offer_sequence": offer_sequence, "queue_wait_ms": round(max(0, row["started_monotonic"] - offer_monotonic) * 1000, 2), "offer_to_finish_ms": round(max(0, row["finished_monotonic"] - offer_monotonic) * 1000, 2)})
                    if row.get("error") == "InterruptedError":
                        row["event"] = "cancelled"
                    else:
                        row["event"] = "completed"
                    if assistant:
                        row["assistant_complete"] = row["ndjson_events"][-1:] == ["done"]
                        row["assistant_marker"] = body["messages"][0]["content"].rsplit(" ", 1)[-1]
                    key = ("assistant" if assistant else "user", offer_sequence)
                    with metrics_lock:
                        if key in pending:
                            with guard:
                                append_row(row)
                            del pending[key]
                finally:
                    work_queue.task_done()

        user_threads = [threading.Thread(target=worker, args=(user_queue, False), daemon=True) for _ in range(args.concurrency)]
        public_threads = [threading.Thread(target=worker, args=(public_queue, False), daemon=True) for _ in user_sessions]
        assistant_threads = [threading.Thread(target=worker, args=(assistant_queue, True), daemon=True) for _ in assistant_sessions]
        for thread in user_threads + public_threads + assistant_threads:
            thread.start()
        try:
            warmup.wait(timeout=args.request_deadline_seconds + 2)
        except threading.BrokenBarrierError as exc:
            stop.set()
            raise RuntimeError("HTTP worker warmup did not complete") from exc
        if stop.is_set() or warmup_errors:
            stop.set()
            raise RuntimeError("HTTP worker warmup failed; trial incomplete")
        warmup_finished_epoch = time.time()

        started_epoch = time.time()
        started_mono = time.monotonic()
        workload_end = started_mono + args.duration_seconds
        user_rate = args.offered_rps - (args.assistant_offered_rps if assistant_sessions else 0)

        def schedule_users() -> None:
            seq = 0
            while True:
                if stop.is_set():
                    return
                due = started_mono + seq / user_rate
                if due >= workload_end:
                    return
                delay = due - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                user_index = seq % len(user_sessions)
                path_index = (seq // len(user_sessions)) % 3
                session = user_sessions[user_index]
                path = ("/", "/api/v1/me", "/api/v1/me/responsibilities")[path_index]
                headers = {} if path == "/" else {"Cookie": session["cookie"]}
                task = (session, path, None, headers, user_index, started_epoch + seq / user_rate, seq, due)
                with metrics_lock:
                    counters["user_offered"] += 1
                    with guard:
                        partial.write(json.dumps({"event": "offered", "kind": "user", "offer_sequence": seq, "offer_epoch": task[5], "user_index": user_index, "op": path}, sort_keys=True) + "\n")
                    try:
                        (public_queue if path == "/" else user_queue).put_nowait(task)
                        counters["user_accepted"] += 1
                        pending[("user", seq)] = {"kind": "user", "offer_sequence": seq, "offer_epoch": task[5], "user_index": user_index, "op": path}
                        with guard:
                            partial.write(json.dumps({"event": "accepted", **pending[("user", seq)]}, sort_keys=True) + "\n")
                        counters["user_queue_peak"] = max(counters["user_queue_peak"], user_queue.qsize() + public_queue.qsize())
                    except queue.Full:
                        counters["user_dropped"] += 1
                        with guard:
                            partial.write(json.dumps({"event": "dropped", "kind": "user", "offer_sequence": seq, "offer_epoch": task[5], "user_index": user_index, "op": path}, sort_keys=True) + "\n")
                seq += 1

        def schedule_assistant() -> None:
            seq = 0
            rate = args.assistant_offered_rps
            while assistant_sessions:
                if stop.is_set():
                    return
                due = started_mono + seq / rate
                if due >= workload_end:
                    return
                delay = due - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                session_number = seq % len(assistant_sessions)
                session = assistant_sessions[session_number]
                user_index = session["index"]
                marker = f"LOAD_USER_{user_index}_SEED_{args.seed}_{seq}"
                body = {"language": ("en", "fr", "ar")[user_index % 3], "messages": [{"role": "user", "content": "Qualification stream test " + marker}]}
                headers = {"Cookie": session["cookie"], "X-CSRF-Token": session["csrf"], "Accept": "application/x-ndjson"}
                task = (session, "/api/v1/assistant/chat", body, headers, user_index, started_epoch + seq / rate, seq, due)
                with guard:
                    assistant_markers[marker] = user_index
                with metrics_lock:
                    counters["assistant_offered"] += 1
                    with guard:
                        partial.write(json.dumps({"event": "offered", "kind": "assistant", "offer_sequence": seq, "offer_epoch": task[5], "user_index": user_index, "op": task[1]}, sort_keys=True) + "\n")
                    try:
                        assistant_queue.put_nowait(task)
                        counters["assistant_accepted"] += 1
                        pending[("assistant", seq)] = {"kind": "assistant", "offer_sequence": seq, "offer_epoch": task[5], "user_index": user_index, "op": task[1]}
                        with guard:
                            partial.write(json.dumps({"event": "accepted", **pending[("assistant", seq)]}, sort_keys=True) + "\n")
                        counters["assistant_queue_peak"] = max(counters["assistant_queue_peak"], assistant_queue.qsize())
                    except queue.Full:
                        counters["assistant_dropped"] += 1
                        with guard:
                            partial.write(json.dumps({"event": "dropped", "kind": "assistant", "offer_sequence": seq, "offer_epoch": task[5], "user_index": user_index, "op": task[1]}, sort_keys=True) + "\n")
                seq += 1

        assistant_scheduler = threading.Thread(target=schedule_assistant, daemon=True)
        assistant_scheduler.start()
        schedule_users()
        assistant_scheduler.join()
        measure_end = time.monotonic()
        drain_deadline = time.monotonic() + args.drain_deadline_seconds
        cleanup_reserve = min(1.0, args.drain_deadline_seconds / 2)
        work_deadline = drain_deadline - cleanup_reserve
        while (public_queue.unfinished_tasks or user_queue.unfinished_tasks or assistant_queue.unfinished_tasks) and time.monotonic() < work_deadline and not stop.is_set():
            time.sleep(min(0.05, max(0, work_deadline - time.monotonic())))
        with metrics_lock:
            incomplete = bool(public_queue.unfinished_tasks or user_queue.unfinished_tasks or assistant_queue.unfinished_tasks or pending)
        if incomplete:
            stop.set()
            with children_lock:
                children = list(active_children)
                for child in children:
                    if child.poll() is None:
                        try:
                            child.kill()
                        except ProcessLookupError:
                            pass
            for child in children:
                try:
                    child.wait(timeout=max(0, drain_deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    pass
            with metrics_lock:
                cancelled = list(pending.values())
                pending.clear()
                with guard:
                    for item in cancelled:
                        partial.write(json.dumps({"event": "cancelled", "reason": "drain_deadline_or_cancellation", **item}, sort_keys=True) + "\n")
                    partial.flush()
                    cancelled_rows = sum(row.get("event") == "cancelled" for row in rows)
                    failed = sum(row.get("event") != "cancelled" and (bool(row.get("error")) or not 200 <= row.get("status", 0) < 400 or row.get("assistant_complete") is False) for row in rows)
                    write_status(json.dumps({"state": "incomplete", "reason": "drain_deadline_or_cancellation", "offered_total": counters["user_offered"] + counters["assistant_offered"], "accepted_total": counters["user_accepted"] + counters["assistant_accepted"], "dropped_total": counters["user_dropped"] + counters["assistant_dropped"], "completed_total": len(rows) - cancelled_rows, "failed_total": failed, "cancelled_total": len(cancelled) + cancelled_rows, "user_unfinished": user_queue.unfinished_tasks + public_queue.unfinished_tasks, "assistant_unfinished": assistant_queue.unfinished_tasks, **counters}) + "\n")
            # Wake idle workers and discard already-accounted queued tasks.
            for work_queue in (public_queue, user_queue, assistant_queue):
                while True:
                    try:
                        work_queue.get_nowait()
                        work_queue.task_done()
                    except queue.Empty:
                        break
            for thread in user_threads + public_threads + assistant_threads:
                thread.join(timeout=max(0, drain_deadline - time.monotonic()))
            raise RuntimeError("workload queue did not drain before deadline; partial evidence retained")
        for _ in user_threads:
            user_queue.put(None)
        for _ in public_threads:
            public_queue.put(None)
        for _ in assistant_threads:
            assistant_queue.put(None)
        for thread in user_threads + public_threads + assistant_threads:
            thread.join(timeout=10)
        finished_epoch = time.time()
        cancelled_rows = sum(row.get("event") == "cancelled" for row in rows)
        failed = sum(row.get("event") != "cancelled" and (bool(row.get("error")) or not 200 <= row.get("status", 0) < 400 or row.get("assistant_complete") is False) for row in rows)
        return started_epoch, finished_epoch, {**counters, "warmup_workers": worker_count, "warmup_finished_epoch": warmup_finished_epoch, "measurement_duration_seconds": args.duration_seconds, "drain_duration_seconds": round(max(0, time.monotonic() - measure_end), 3), "offered_total": counters["user_offered"] + counters["assistant_offered"], "accepted_total": counters["user_accepted"] + counters["assistant_accepted"], "completed_total": len(rows) - cancelled_rows, "failed_total": failed, "cancelled_total": cancelled_rows, "dropped_total": counters["user_dropped"] + counters["assistant_dropped"], "offered_rps_configured": args.offered_rps, "assistant_offered_rps_configured": args.assistant_offered_rps if assistant_sessions else 0}

    def user_loop(index: int) -> None:
        nonlocal cycle
        account = accounts[index % len(accounts)]
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        login = request(opener, "POST", "/api/auth/sign-in/email", {"email": account["email"], "password": account["password"]})
        login["op"] = "login"
        with guard:
            append_row(login)
        if login["status"] != 200:
            return
        cookie_header = "; ".join(login["set_cookies"])
        me = request(opener, "GET", "/api/v1/me", headers={"Cookie": cookie_header})
        with guard:
            append_row(me)
        csrf = (me.get("response_json") or {}).get("csrfToken")
        if me["status"] != 200 or not csrf:
            return
        rng = random.Random(args.seed + index)
        while time.monotonic() < end and not stop.is_set():
            cycle += 1
            for path in ("/", "/api/v1/me", "/api/v1/me/responsibilities"):
                row = request(opener, "GET", path, headers={"Cookie": cookie_header})
                with guard:
                    append_row(row)
            if args.think_time_ms:
                time.sleep(args.think_time_ms / 1000)

    def assistant_loop(index: int) -> None:
        account_index = (index + args.concurrency) % len(accounts)
        account = accounts[account_index]
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        login = request(opener, "POST", "/api/auth/sign-in/email", {"email": account["email"], "password": account["password"]})
        login["op"] = "assistant-login"
        with guard:
            append_row(login)
        if login["status"] != 200:
            return
        cookie_header = "; ".join(login["set_cookies"])
        me = request(opener, "GET", "/api/v1/me", headers={"Cookie": cookie_header})
        with guard:
            append_row(me)
        csrf = (me.get("response_json") or {}).get("csrfToken")
        if me["status"] != 200 or not csrf:
            return
        sequence = 0
        while time.monotonic() < end and not stop.is_set():
            marker = f"LOAD_USER_{account_index}_SEED_{args.seed}_{sequence}"
            row = request(opener, "POST", "/api/v1/assistant/chat", {"language": ("en", "fr", "ar")[account_index % 3], "messages": [{"role": "user", "content": "Qualification stream test " + marker}]}, {"Cookie": cookie_header, "X-CSRF-Token": csrf, "Accept": "application/x-ndjson"})
            row["assistant_complete"] = row["ndjson_events"][-1:] == ["done"]
            row["assistant_marker"] = marker
            row["user_index"] = account_index
            with guard:
                assistant_markers[marker] = account_index
                append_row(row)
            sequence += 1
            if args.assistant_every > 1:
                time.sleep(args.think_time_ms * args.assistant_every / 1000)

    open_loop_metrics = None
    if args.rate_matched:
        started, finished, open_loop_metrics = run_rate_matched()
    else:
        started = time.time()
        pool_workers = args.concurrency + (args.assistant_concurrency if args.assistant_every else 0)
        with concurrent.futures.ThreadPoolExecutor(max_workers=pool_workers) as pool:
            futures = [pool.submit(user_loop, i) for i in range(args.concurrency)]
            if args.assistant_every:
                futures += [pool.submit(assistant_loop, i) for i in range(args.assistant_concurrency)]
            for future in futures:
                future.result()
        finished = time.time()
    with children_lock:
        children = list(active_children)
        for child in children:
            if child.poll() is None:
                try:
                    child.kill()
                except ProcessLookupError:
                    pass
    for child in children:
        child.wait()
    if stop.is_set():
        partial.flush()
        partial.close()
        write_status(json.dumps({"state": "incomplete", "reason": "cancelled", "completed": len(rows), "finished_epoch": time.time()}) + "\n")
        print("workload cancelled; partial evidence retained", file=sys.stderr)
        return 1
    for row in rows:
        if not row.get("assistant_marker"):
            continue
        for marker, owner in assistant_markers.items():
            if owner != row.get("user_index") and marker in row.get("assistant_text", ""):
                row["cross_user_marker_leak"] = True
                break
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w") as stream:
        for row in rows:
            safe_row = {key: value for key, value in row.items() if key not in ("set_cookies", "response_json")}
            text_body = safe_row.pop("assistant_text", "")
            if row.get("op", "").endswith("/assistant/chat"):
                safe_row["assistant_text_sha256"] = hashlib.sha256(text_body.encode()).hexdigest()
                safe_row["assistant_text_length"] = len(text_body)
            safe_row["cookie_count"] = len(row.get("set_cookies", []))
            safe_row["csrf_token_present"] = bool((row.get("response_json") or {}).get("csrfToken"))
            stream.write(json.dumps({"ts": time.time(), **safe_row}, sort_keys=True) + "\n")
    latencies = [row["latency_ms"] for row in rows if row["op"] not in ("login", "assistant-login") and row["status"]]
    measure_latency = lambda row: row.get("offer_to_finish_ms", row["latency_ms"])
    website_latencies = [measure_latency(row) for row in rows if row["op"] == "/" and row["status"]]
    authenticated_latencies = [measure_latency(row) for row in rows if row["op"].startswith("/api/v1/me") and row["status"]]
    errors = [row for row in rows if row["error"] or not (200 <= row["status"] < 400) or row.get("assistant_complete") is False or row.get("cross_user_marker_leak") is True]
    assistant = [row for row in rows if row["op"].endswith("/assistant/chat")]
    error_codes: dict[str, int] = {}
    for row in errors:
        code = row.get("api_error_code")
        if code:
            error_codes[code] = error_codes.get(code, 0) + 1
    total_count = open_loop_metrics["offered_total"] if open_loop_metrics else len(rows)
    duration = open_loop_metrics["measurement_duration_seconds"] if open_loop_metrics else max(0.001, finished - started)
    report = {"started_epoch": started, "finished_epoch": finished, "duration_seconds": round(finished - started, 2), "configured_concurrency": args.concurrency, "assistant_concurrency": args.assistant_concurrency if args.assistant_every else 0, "think_time_ms": args.think_time_ms, "configured_duration_seconds": args.duration_seconds, "assistant_every": args.assistant_every, "seed": args.seed, "request_count": len(rows), "throughput_rps": round(len(rows) / max(0.001, duration), 3), "website_requests_per_second": round(sum(row["op"] == "/" for row in rows) / max(0.001, duration), 3), "error_count": len(errors) + (open_loop_metrics["dropped_total"] if open_loop_metrics else 0), "assistant_streams": len(assistant), "assistant_completed": sum(bool(row.get("assistant_complete")) for row in assistant), "assistant_first_token_ms_p50": percentile([row["first_token_ms"] for row in assistant if row["first_token_ms"] is not None], .5), "assistant_completion_ms_p95": percentile([measure_latency(row) for row in assistant if row.get("assistant_complete")], .95), "latency_ms": {"website_p50": percentile(website_latencies, .5), "website_p95": percentile(website_latencies, .95), "website_p99": percentile(website_latencies, .99), "authenticated_api_p50": percentile(authenticated_latencies, .5), "authenticated_api_p95": percentile(authenticated_latencies, .95), "authenticated_api_p99": percentile(authenticated_latencies, .99), "all_http_p50": percentile(latencies, .5), "all_http_p95": percentile(latencies, .95), "all_http_p99": percentile(latencies, .99)}, "output": str(args.output)}
    if open_loop_metrics:
        report["rate_matched"] = {**open_loop_metrics, "achieved_rps": round(len(rows) / duration, 3), "queue_aware_website_p95_ms": percentile(website_latencies, .95), "queue_aware_authenticated_api_p95_ms": percentile(authenticated_latencies, .95)}
    report["api_error_codes"] = error_codes
    report["cross_user_marker_leaks"] = sum(bool(row.get("cross_user_marker_leak")) for row in assistant)
    partial.close()
    write_status(json.dumps({"state": "complete" if not stop.is_set() else "incomplete", "completed": len(rows), "finished_epoch": time.time()}) + "\n")
    print(json.dumps(report, sort_keys=True))
    return 1 if errors or stop.is_set() else 0


if __name__ == "__main__":
    raise SystemExit(main())
