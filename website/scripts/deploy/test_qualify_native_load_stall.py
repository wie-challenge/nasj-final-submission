#!/usr/bin/env python3
"""Exercise a stalled assistant response through the real load-driver process."""
import http.server
import json
import os
from pathlib import Path
import subprocess
import signal
import socket
import sys
import tempfile
import threading
import time
import unittest

SCRIPT = Path(__file__).with_name("qualify-native-load.py")


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path.endswith("/assistant/chat"):
            if getattr(self.server, "drip_headers", False):
                try:
                    for byte in b"HTTP/1.1 200 OK\r\nContent-Type: application/x-ndjson\r\n\r\n":
                        self.connection.sendall(bytes([byte]))
                        time.sleep(0.08)
                except OSError:
                    pass
                return
            if getattr(self.server, "drop_assistant", False):
                self.connection.shutdown(2)
                self.connection.close()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            if getattr(self.server, "drip_body", False):
                try:
                    for _ in range(40):
                        self.wfile.write(b" ")
                        self.wfile.flush()
                        time.sleep(0.08)
                except OSError:
                    pass
                return
            time.sleep(3)
            return
        self.send_response(200)
        self.send_header("Set-Cookie", "session=synthetic")
        self.end_headers()
        self.wfile.write(b"{}")

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"csrfToken":"synthetic"}')


class StallTests(unittest.TestCase):
    def test_public_offer_runs_while_same_actor_authenticated_request_is_stalled(self):
        class BlockingHandler(Handler):
            def do_GET(self):
                if self.path == "/api/v1/me/responsibilities":
                    time.sleep(0.65)
                if self.path == "/" and self.headers.get("Cookie"):
                    self.send_error(400, "unexpected authenticated homepage request")
                    return
                super().do_GET()

        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), BlockingHandler) as server, tempfile.TemporaryDirectory() as directory:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}]))
                output = root / "requests.jsonl"
                result = subprocess.run([
                    sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}",
                    "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "1",
                    "--concurrency", "1", "--rate-matched", "--offered-rps", "6",
                    "--request-deadline-seconds", "3", "--drain-deadline-seconds", "4",
                ], capture_output=True, text=True, timeout=8)
                self.assertEqual(result.returncode, 0, result.stderr)
                rows = [json.loads(line) for line in output.read_text().splitlines()]
                self.assertEqual(len(rows), 6)
                by_offer = {row["offer_sequence"]: row for row in rows}
                stalled = by_offer[2]
                homepage = by_offer[3]
                self.assertEqual(homepage["op"], "/")
                self.assertLess(stalled["started_epoch"], homepage["started_epoch"])
                self.assertLess(homepage["finished_epoch"], stalled["finished_epoch"])
                self.assertLessEqual(stalled["finished_epoch"], by_offer[4]["started_epoch"])
                self.assertIn("http_to_headers_ms", homepage)
                self.assertIn("http_body_ms", homepage)
            finally:
                server.shutdown()

    def test_workers_are_warmed_before_scheduled_arrivals(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                output = root / "requests.jsonl"
                result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "1", "--concurrency", "2", "--rate-matched", "--offered-rps", "4", "--request-deadline-seconds", "2", "--drain-deadline-seconds", "3"], capture_output=True, text=True, timeout=6)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["rate_matched"]["warmup_workers"], 4)
                self.assertLessEqual(report["rate_matched"]["warmup_finished_epoch"], report["started_epoch"])
                self.assertEqual(report["rate_matched"]["offered_total"], 4)
                self.assertEqual(report["rate_matched"]["completed_total"], 4)
        finally:
            server.shutdown()
            server.server_close()

    def test_trickling_ndjson_is_bounded_by_absolute_deadline(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.drip_body = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                output = root / "requests.jsonl"
                started = time.monotonic()
                result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "1", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "2", "--assistant-offered-rps", "0.5", "--request-deadline-seconds", "0.7", "--drain-deadline-seconds", "1"], capture_output=True, text=True, timeout=5)
                self.assertLess(time.monotonic() - started, 3)
                self.assertNotEqual(result.returncode, 0)
                rows = [json.loads(line) for line in Path(str(output) + ".partial").read_text().splitlines()]
                self.assertTrue(any(row.get("event") == "completed" and row.get("error") == "TimeoutError" for row in rows))
        finally:
            server.shutdown()
            server.server_close()

    def test_stalled_connect_and_request_write_are_bounded(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for operation in ("connect", "sendall"):
                with self.subTest(operation=operation), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    accounts = root / "accounts.json"
                    accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                    (root / "sitecustomize.py").write_text(f'''import urllib.request,socket,time\n_orig=urllib.request.urlopen\ndef urlopen(req,*a,**kw):\n if req.full_url.endswith("/assistant/chat"):\n  def stuck(*args,**kwargs): time.sleep(10); raise OSError("synthetic socket stall")\n  socket.socket.{operation}=stuck\n return _orig(req,*a,**kw)\nurllib.request.urlopen=urlopen\n''')
                    output = root / "requests.jsonl"
                    started = time.monotonic()
                    result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "1", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "2", "--assistant-offered-rps", "0.5", "--request-deadline-seconds", "0.7", "--drain-deadline-seconds", "1"], capture_output=True, text=True, timeout=5, env=dict(os.environ, PYTHONPATH=str(root)))
                    self.assertLess(time.monotonic() - started, 3)
                    self.assertNotEqual(result.returncode, 0)
                    rows = [json.loads(line) for line in Path(str(output) + ".partial").read_text().splitlines()]
                    self.assertTrue(any(row.get("event") == "completed" and row.get("error") == "TimeoutError" for row in rows))
        finally:
            server.shutdown()
            server.server_close()

    def test_stalled_dns_is_bounded_by_absolute_deadline(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                (root / "sitecustomize.py").write_text('''import urllib.request,socket,time\n_orig=urllib.request.urlopen\ndef urlopen(req,*a,**kw):\n if req.full_url.endswith("/assistant/chat"):\n  def stuck(*args,**kwargs): time.sleep(10); raise OSError("synthetic DNS stall")\n  socket.getaddrinfo=stuck\n return _orig(req,*a,**kw)\nurllib.request.urlopen=urlopen\n''')
                output = root / "requests.jsonl"
                started = time.monotonic()
                result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "1", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "2", "--assistant-offered-rps", "0.5", "--request-deadline-seconds", "0.7", "--drain-deadline-seconds", "1"], capture_output=True, text=True, timeout=5, env=dict(os.environ, PYTHONPATH=str(root)))
                self.assertLess(time.monotonic() - started, 3)
                self.assertNotEqual(result.returncode, 0)
                rows = [json.loads(line) for line in Path(str(output) + ".partial").read_text().splitlines()]
                self.assertTrue(any(row.get("event") == "completed" and row.get("error") == "TimeoutError" for row in rows))
        finally:
            server.shutdown()
            server.server_close()

    def test_stalled_tls_handshake_is_bounded_by_absolute_deadline(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        def stall_tls():
            try:
                connection, _ = listener.accept()
                with connection:
                    time.sleep(3)
            except OSError:
                pass
        threading.Thread(target=stall_tls, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                (root / "sitecustomize.py").write_text(f'''import urllib.request\n_orig=urllib.request.urlopen\ndef urlopen(req,*a,**kw):\n if req.full_url.endswith("/assistant/chat"):\n  req.full_url="https://127.0.0.1:{listener.getsockname()[1]}/api/v1/assistant/chat"\n return _orig(req,*a,**kw)\nurllib.request.urlopen=urlopen\n''')
                output = root / "requests.jsonl"
                started = time.monotonic()
                result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "1", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "2", "--assistant-offered-rps", "0.5", "--request-deadline-seconds", "0.7", "--drain-deadline-seconds", "1"], capture_output=True, text=True, timeout=5, env=dict(os.environ, PYTHONPATH=str(root)))
                self.assertLess(time.monotonic() - started, 3)
                self.assertNotEqual(result.returncode, 0)
                rows = [json.loads(line) for line in Path(str(output) + ".partial").read_text().splitlines()]
                self.assertTrue(any(row.get("event") == "completed" and row.get("error") == "TimeoutError" for row in rows))
        finally:
            listener.close()
            server.shutdown()
            server.server_close()

    def test_killed_supervisor_retains_offer_ledger_and_kills_request_children(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                output = root / "requests.jsonl"
                process = subprocess.Popen([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "30", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "4", "--assistant-offered-rps", "1", "--request-deadline-seconds", "20", "--drain-deadline-seconds", "2"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                deadline = time.monotonic() + 5
                children = set()
                partial = Path(str(output) + ".partial")
                while time.monotonic() < deadline:
                    for entry in Path(f"/proc/{process.pid}/task").glob("*/children"):
                        try:
                            children.update(int(pid) for pid in entry.read_text().split())
                        except FileNotFoundError:
                            pass
                    if children and partial.exists() and '"event": "accepted"' in partial.read_text():
                        break
                    time.sleep(0.05)
                self.assertTrue(children)
                os.kill(process.pid, signal.SIGKILL)
                process.wait(timeout=3)
                def alive(pid):
                    try:
                        return Path(f"/proc/{pid}/stat").read_text().split(") ")[1][0] != "Z"
                    except FileNotFoundError:
                        return False
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline and any(alive(pid) for pid in children):
                    time.sleep(0.05)
                self.assertFalse(any(alive(pid) for pid in children))
                self.assertEqual(json.loads(Path(str(output) + ".status.json").read_text())["state"], "incomplete")
                rows = [json.loads(line) for line in partial.read_text().splitlines()]
                self.assertTrue(any(row.get("event") == "offered" for row in rows))
                self.assertTrue(any(row.get("event") == "accepted" for row in rows))
                self.assertFalse(output.exists())
                recovered = subprocess.run([sys.executable, str(SCRIPT.with_name("recover_qualification_load.py")), str(partial)], capture_output=True, text=True, check=True)
                ledger = json.loads(recovered.stdout)
                self.assertEqual(ledger["state"], "incomplete")
                self.assertEqual(ledger["offered"], ledger["completed"] + ledger["cancelled"] + ledger["dropped"] + ledger["interrupted_inflight"] + ledger["undetermined_disposition"])
        finally:
            server.shutdown()
            server.server_close()

    def test_cancelled_closed_loop_has_only_incomplete_evidence(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}]))
                output = root / "requests.jsonl"
                process = subprocess.Popen([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "30", "--concurrency", "1", "--target-rps", "0.1", "--request-deadline-seconds", "2"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                partial = Path(str(output) + ".partial")
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline and (not partial.exists() or partial.stat().st_size == 0):
                    time.sleep(0.05)
                process.send_signal(signal.SIGTERM)
                stdout, _ = process.communicate(timeout=3)
                self.assertNotEqual(process.returncode, 0)
                self.assertEqual(stdout, "")
                self.assertFalse(output.exists())
                self.assertEqual(json.loads(Path(str(output) + ".status.json").read_text())["state"], "incomplete")
        finally:
            server.shutdown()
            server.server_close()

    def test_dripping_headers_cannot_extend_absolute_deadline(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.drip_headers = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                output = root / "requests.jsonl"
                started = time.monotonic()
                result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "1", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "2", "--assistant-offered-rps", "0.5", "--request-deadline-seconds", "0.7", "--drain-deadline-seconds", "1"], capture_output=True, text=True, timeout=5)
                self.assertLess(time.monotonic() - started, 3)
                self.assertNotEqual(result.returncode, 0)
                report = json.loads(result.stdout)
                self.assertEqual(report["rate_matched"]["offered_total"], report["rate_matched"]["completed_total"] + report["rate_matched"]["dropped_total"])
                rows = [json.loads(line) for line in Path(str(output) + ".partial").read_text().splitlines()]
                assistant = next(row for row in rows if row["op"].endswith("assistant/chat") and row.get("event") == "completed")
                self.assertEqual(assistant["error"], "TimeoutError")
                self.assertLess(assistant["offer_to_finish_ms"], 1200)
        finally:
            server.shutdown()
            server.server_close()

    def test_unexpected_worker_exception_does_not_strand_queue(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                (root / "sitecustomize.py").write_text('''import urllib.request\n_original = urllib.request.build_opener\nclass Wrapper:\n def __init__(self, inner): self.inner=inner\n def open(self, req, *args, **kwargs):\n  if req.full_url.endswith("/assistant/chat"): raise RuntimeError("injected worker failure")\n  return self.inner.open(req, *args, **kwargs)\ndef build(*args, **kwargs): return Wrapper(_original(*args, **kwargs))\nurllib.request.build_opener=build\n''')
                output = root / "requests.jsonl"
                environment = dict(os.environ, PYTHONPATH=str(root))
                result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "1", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "2", "--assistant-offered-rps", "0.5", "--request-deadline-seconds", "2", "--drain-deadline-seconds", "3"], capture_output=True, text=True, timeout=6, env=environment)
                self.assertNotEqual(result.returncode, 0)
                report = json.loads(result.stdout)
                self.assertEqual(report["rate_matched"]["accepted_total"], report["rate_matched"]["completed_total"])
                rows = [json.loads(line) for line in Path(str(output) + ".partial").read_text().splitlines()]
                self.assertTrue(any(row.get("error") == "RuntimeError" for row in rows))
        finally:
            server.shutdown()
            server.server_close()

    def test_connection_loss_is_recorded_and_accounted(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        server.drop_assistant = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                output = root / "requests.jsonl"
                result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "1", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "2", "--assistant-offered-rps", "0.5", "--request-deadline-seconds", "1", "--drain-deadline-seconds", "2"], capture_output=True, text=True, timeout=6)
                self.assertNotEqual(result.returncode, 0)
                report = json.loads(result.stdout)
                rate = report["rate_matched"]
                self.assertEqual(rate["accepted_total"], rate["completed_total"])
                self.assertGreaterEqual(rate["failed_total"], 1)
                rows = [json.loads(line) for line in Path(str(output) + ".partial").read_text().splitlines()]
                self.assertTrue(any(r["op"].endswith("assistant/chat") and r.get("error") for r in rows))
        finally:
            server.shutdown()
            server.server_close()

    def test_stalled_stream_expires_and_preserves_partial_evidence(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                output = root / "requests.jsonl"
                started = time.monotonic()
                result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "2", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "4", "--assistant-offered-rps", "1", "--request-deadline-seconds", "0.6", "--drain-deadline-seconds", "2"], capture_output=True, text=True, timeout=8)
                self.assertLess(time.monotonic() - started, 7)
                self.assertNotEqual(result.returncode, 0)
                partial = Path(str(output) + ".partial")
                self.assertTrue(partial.exists())
                rows = [json.loads(line) for line in partial.read_text().splitlines()]
                self.assertTrue(any(row["op"].endswith("/assistant/chat") and row.get("error") for row in rows))
                self.assertNotIn("synthetic", partial.read_text())
        finally:
            server.shutdown()
            server.server_close()

    def test_cancellation_leaves_explicit_incomplete_status(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                output = root / "requests.jsonl"
                process = subprocess.Popen([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "30", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "4", "--assistant-offered-rps", "1", "--request-deadline-seconds", "1", "--drain-deadline-seconds", "2"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                time.sleep(0.8)
                children = set()
                for entry in Path(f"/proc/{process.pid}/task").glob("*/children"):
                    try:
                        children.update(int(pid) for pid in entry.read_text().split())
                    except FileNotFoundError:
                        pass
                os.kill(process.pid, signal.SIGTERM)
                process.communicate(timeout=6)
                self.assertNotEqual(process.returncode, 0)
                status = json.loads(Path(str(output) + ".status.json").read_text())
                self.assertEqual(status["state"], "incomplete")
                self.assertTrue(Path(str(output) + ".partial").exists())
                self.assertTrue(all(not Path(f"/proc/{pid}").exists() for pid in children))
        finally:
            server.shutdown()
            server.server_close()

    def test_saturated_queue_accounts_for_drops(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                output = root / "requests.jsonl"
                result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "2", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "12", "--assistant-offered-rps", "10", "--queue-capacity", "1", "--request-deadline-seconds", "0.6", "--drain-deadline-seconds", "3"], capture_output=True, text=True, timeout=8)
                self.assertNotEqual(result.returncode, 0)
                report = json.loads(result.stdout)
                rate = report["rate_matched"]
                self.assertGreater(rate["dropped_total"], 0)
                self.assertEqual(rate["offered_total"], rate["accepted_total"] + rate["dropped_total"])
                self.assertEqual(rate["accepted_total"], rate["completed_total"])
        finally:
            server.shutdown()
            server.server_close()

    def test_drain_deadline_marks_incomplete_and_returns(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                accounts = root / "accounts.json"
                accounts.write_text(json.dumps([{"email": "a", "password": "a"}, {"email": "b", "password": "b"}]))
                output = root / "requests.jsonl"
                started = time.monotonic()
                result = subprocess.run([sys.executable, str(SCRIPT), "--base-url", f"http://127.0.0.1:{server.server_port}", "--accounts", str(accounts), "--output", str(output), "--duration-seconds", "1", "--concurrency", "1", "--assistant-every", "1", "--assistant-concurrency", "1", "--rate-matched", "--offered-rps", "2", "--assistant-offered-rps", "0.5", "--request-deadline-seconds", "20", "--drain-deadline-seconds", "0.2"], capture_output=True, text=True, timeout=5)
                self.assertLess(time.monotonic() - started, 4)
                self.assertNotEqual(result.returncode, 0)
                status = json.loads(Path(str(output) + ".status.json").read_text())
                self.assertEqual(status["state"], "incomplete")
                self.assertEqual(status["reason"], "drain_deadline_or_cancellation")
                self.assertEqual(status["offered_total"], status["completed_total"] + status["cancelled_total"] + status["dropped_total"])
                self.assertGreaterEqual(status["cancelled_total"], 1)
                self.assertFalse(output.exists())
                partial = Path(str(output) + ".partial")
                self.assertTrue(partial.exists())
                self.assertTrue(any(json.loads(line).get("event") == "cancelled" for line in partial.read_text().splitlines()))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
