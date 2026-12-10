#!/usr/bin/env python3
"""Mocked-service fault tests for D5 recovery; not guest/reboot qualification."""
import fcntl
import importlib.util
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

source = Path(__file__).with_name("nasj-bluegreen-recover.py")
spec = importlib.util.spec_from_file_location("recover", source)
recovery_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery_module)


class SimulatedHost:
    def __init__(self, active=None, ready=None, nginx=True, reload_ok=True, ps_children="", readiness_failures=0):
        self.units = set(active if active is not None else {"nasj-api@blue.service", "nasj-web@blue.service", "nasj-worker@blue.service"})
        self.ready = set(ready or {"blue", "green"})
        self.nginx = nginx
        self.reload_ok = reload_ok
        self.ps_children = ps_children
        self.readiness_failures = readiness_failures
        self.calls = []

    def __call__(self, argv, check=True):
        self.calls.append(argv)

        class Result:
            returncode = 0
            stdout = ""
            stderr = ""

        result = Result()
        if argv[:2] == ["systemctl", "is-active"]:
            unit = argv[-1]
            if unit == "nginx.service":
                result.returncode = 0 if self.nginx else 3
            else:
                result.returncode = 0 if unit in self.units else 3
        elif argv[:2] == ["systemctl", "start"]:
            self.units.update(argv[2:])
        elif argv[:2] == ["systemctl", "stop"]:
            self.units.difference_update(argv[2:])
            if "nginx.service" in argv[2:]:
                self.nginx = False
        elif argv[0] == "ps":
            result.stdout = self.ps_children
        elif argv[:2] == ["nginx", "-s"] and not self.reload_ok:
            result.returncode = 1
        elif argv[:2] == ["curl", "-fsS"]:
            url = argv[-1]
            slot = "blue" if ":1/" in url or ":2/" in url else "green"
            if self.readiness_failures:
                self.readiness_failures -= 1
                result.returncode = 7
            else:
                result.returncode = 0 if slot in self.ready else 7
        elif argv[0] == "/usr/bin/python3":
            # The installer utility is stubbed; this confirms recovery invokes
            # the existing journal utility while holding the D5 lock.
            result.returncode = 0
        if result.returncode and check:
            raise recovery_module.RecoveryError(f"{argv[0]} failed (simulated)")
        return result


def fixture(route="green", phase="traffic_switched", current="old"):
    temp = tempfile.TemporaryDirectory()
    root = Path(temp.name)
    owner = os.getuid()
    releases, routes, receipts, state, claims = (root / name for name in ("releases", "routes", "auth", "state", "claims"))
    for directory in (releases, routes, receipts, state, claims):
        directory.mkdir()
    old_sha, candidate_sha = "c" * 40, "a" * 40
    old_digest, candidate_digest = "d" * 64, "b" * 64
    for name, sha, digest in (("old", old_sha, old_digest), (candidate_sha, candidate_sha, candidate_digest)):
        release = releases / name
        release.mkdir()
        (release / ".release.json").write_text(json.dumps({"sha": sha, "worker_protocol": "v1", "rollback_compatible": True}))
        (release / ".artifact-sha256").write_text(digest)
    blue_route, green_route = routes / "routes.blue.conf", routes / "routes.green.conf"
    blue_route.write_text("blue")
    green_route.write_text("green")
    active_route = routes / "routes.active.conf"
    active_route.symlink_to(green_route if route == "green" else blue_route)
    pending = state / "pending"
    pending.write_text(
        f"{releases / 'old'}\n{releases / candidate_sha}\nstrategy=blue-green\nsha={candidate_sha}\n"
        f"digest=sha256:{candidate_digest}\nphase={phase}\nmigration=unchanged\nbackup_verified=false\n"
        f"migration_approval=none\nactive_slot=blue\ncandidate_slot=green\n"
    )
    pending.chmod(0o600)
    current_link = root / "nasj"
    current_link.symlink_to(releases / "old")
    claim = claims / candidate_sha
    claim.mkdir()
    (claim / "digest").write_text(f"sha256:{candidate_digest}\n")
    (claim / "digest").chmod(0o600)
    manual_auth = receipts / candidate_sha
    manual_auth.write_text(f"sha256:{candidate_digest}\n")
    manual_auth.chmod(0o644)
    (state / "current").write_text(f"{old_sha} {old_digest}\n")
    (state / "previous").write_text(f"{releases / 'older'}\n")
    (state / "current").chmod(0o600)
    (state / "previous").chmod(0o600)
    install_journal = state / "bluegreen-install" / "install-transaction.json"
    lock = os.open(root / "deploy.lock", os.O_CREAT | os.O_RDWR, 0o600)
    nginx_pid = root / "nginx.pid"
    nginx_pid.write_text("100\n")
    fcntl.flock(lock, fcntl.LOCK_EX)
    config = {
        "pending": str(pending), "release_root": str(releases), "authorization_dir": str(receipts),
        "current_link": str(current_link),
        "claims_dir": str(claims), "routes_dir": str(routes), "active_route": str(active_route),
        "nginx_bin": "nginx", "nginx_config": "nginx.conf", "nginx_unit": "nginx.service",
        "d5_state_dir": str(state), "owner_uid": owner, "migration_pending": str(root / "migration.pending"),
        "install_journal": str(install_journal), "package_transaction": str(root / "package-transaction.py"),
        "install_root": str(root), "ports": {"blue": {"api": 1, "web": 2}, "green": {"api": 3, "web": 4}},
        "legacy_worker_unit": "nasj-worker.service", "nginx_pid_file": str(nginx_pid),
        "slot_env_dir": str(root / "run"), "runtime_env": str(root / "runtime.env"),
    }
    (root / "run").mkdir(mode=0o700)
    (root / "runtime.env").write_text("DATABASE_URL=postgres://synthetic\n")
    return temp, root, config, lock, releases, routes, state, install_journal


def expect_error(config, lock, host, match, migration_observation=None):
    try:
        recovery_module.recovery(config, lock, host, migration_observation=migration_observation)
        raise AssertionError(f"expected recovery error matching {match}")
    except recovery_module.RecoveryError as error:
        assert match in str(error), str(error)


# Route and worker side effects occurred but the durable phase/pointers did not:
# observed runtime wins and D5 commits its existing authorized transaction.
t, root, config, lock, releases, routes, state, journal = fixture(route="green", phase="route_switching")
host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-api@green.service", "nasj-web@green.service", "nasj-worker@green.service"})
assert recovery_module.recovery(config, lock, host) == "FINALIZED_D5_TRANSACTION"
assert not Path(config["pending"]).exists()
assert (state / "current").read_text().strip() == f"{'a' * 40} {'b' * 64}"
assert (state / "previous").read_text().strip() == str(releases / "old")
assert Path(config["current_link"]).resolve() == releases / ("a" * 40)
assert recovery_module.recovery(config, lock, host) == "NO_PENDING_D5_TRANSACTION"
t.cleanup()

# Interruption before route switching returns service/worker/routing to old;
# repeated recovery sees no pending operation and causes no further side effect.
t, root, config, lock, releases, routes, state, journal = fixture(route="blue", phase="candidate_starting")
host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service"})
assert recovery_module.recovery(config, lock, host) == "ROLLED_BACK_D5_TRANSACTION"
assert Path(config["active_route"]).resolve() == routes / "routes.blue.conf"
assert Path(config["current_link"]).resolve() == releases / "old"
assert not Path(config["pending"]).exists()
assert f"RELEASE_PATH={releases / 'old'}" in (Path(config["slot_env_dir"]) / "worker-blue.env").read_text()
calls = len(host.calls)
assert recovery_module.recovery(config, lock, host) == "NO_PENDING_D5_TRANSACTION"
assert len(host.calls) == calls
t.cleanup()

# Every persisted phase is reconciled from observed runtime state: pre-route
# phases roll back to old; post-route phases finalize only when candidate API,
# web, route and singleton worker all agree.
for phase in ("activating", "activation_preparing", "candidate_starting", "candidate_ready_check", "route_validation", "route_switching"):
    t, root, config, lock, *_ = fixture(route="blue", phase=phase)
    host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service"})
    assert recovery_module.recovery(config, lock, host) == "ROLLED_BACK_D5_TRANSACTION", phase
    t.cleanup()
for phase in ("traffic_switched", "drain_complete", "worker_stopping", "worker_stopped", "worker_handover_complete", "old_slot_retiring", "activation_complete"):
    t, root, config, lock, *_ = fixture(route="green", phase=phase)
    host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-api@green.service", "nasj-web@green.service", "nasj-worker@green.service"})
    assert recovery_module.recovery(config, lock, host) == "FINALIZED_D5_TRANSACTION", phase
    t.cleanup()

# Candidate failed readiness during startup: return ownership and routing to
# the known-good old slot, then retire the candidate services.
t, root, config, lock, releases, routes, state, journal = fixture(route="blue", phase="candidate_ready_check")
host = SimulatedHost(
    active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-api@green.service", "nasj-web@green.service"},
    ready={"blue"},
)
assert recovery_module.recovery(config, lock, host) == "ROLLED_BACK_D5_TRANSACTION"
assert "nasj-api@green.service" not in host.units and "nasj-web@green.service" not in host.units
t.cleanup()

# Worker handover completed before its phase write. Route remains old, so the
# candidate worker is stopped before D5 restores the singleton old worker.
t, root, config, lock, releases, routes, state, journal = fixture(route="blue", phase="worker_stopping")
host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-worker@green.service"})
assert recovery_module.recovery(config, lock, host) == "ROLLED_BACK_D5_TRANSACTION"
assert "nasj-worker@blue.service" in host.units and "nasj-worker@green.service" not in host.units
t.cleanup()

# After route switch, a failed candidate is rolled back only after old readiness
# and singleton ownership have been restored.
t, root, config, lock, releases, routes, state, journal = fixture(route="green", phase="traffic_switched")
host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-worker@green.service"}, ready={"blue"})
assert recovery_module.recovery(config, lock, host) == "ROLLED_BACK_D5_TRANSACTION"
assert Path(config["active_route"]).resolve() == routes / "routes.blue.conf"
assert "nasj-worker@blue.service" in host.units and "nasj-worker@green.service" not in host.units
assert any(call[:3] == ["nginx", "-s", "reload"] for call in host.calls)
t.cleanup()

# Failed Nginx reload closes the daemon and retains the pending D5 transaction.
t, root, config, lock, routes, *_ = fixture(route="green")
host = SimulatedHost(
    active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-worker@green.service"},
    ready={"blue"}, reload_ok=False,
)
expect_error(config, lock, host, "nginx failed")
assert not host.nginx and Path(config["pending"]).exists()
t.cleanup()

# A bounded drain expiration leaves both slots available and keeps D5 pending.
t, root, config, lock, *_ = fixture(route="green")
config["drain_timeout"] = 0
host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-api@green.service", "nasj-web@green.service", "nasj-worker@blue.service"}, ps_children="424242\n")
original_ticks = recovery_module.proc_start_ticks
recovery_module.proc_start_ticks = lambda pid: 99
try:
    expect_error(config, lock, host, "drain expired")
finally:
    recovery_module.proc_start_ticks = original_ticks
assert Path(config["pending"]).exists()
assert "nasj-api@blue.service" in host.units and "nasj-web@blue.service" in host.units
t.cleanup()

# Invalid pending, migration uncertainty, pointer mismatch and ambiguous worker
# ownership all fail closed without clearing D5 state.
t, root, config, lock, *_ = fixture()
Path(config["pending"]).write_text("broken\n")
expect_error(config, lock, SimulatedHost(), "malformed")
assert Path(config["pending"]).exists()
t.cleanup()

t, root, config, lock, *_ = fixture()
Path(config["migration_pending"]).touch()
expect_error(config, lock, SimulatedHost(), "migration remains pending")
t.cleanup()

# D5 writes a migration_running record before invoking Prisma. An ambiguous
# observation fails closed and preserves the authoritative transaction.
t, root, config, lock, releases, routes, state, _ = fixture(phase="migration_running")
pending_path = Path(config["pending"])
pending_text = pending_path.read_text().replace("strategy=blue-green", "strategy=native")
pending_text = pending_text.replace("migration=unchanged", "migration=approved_expand_contract")
pending_text = pending_text.replace("backup_verified=false", "backup_verified=true")
pending_text = pending_text.replace("migration_approval=none", f"migration_approval=expand-contract {'c' * 40} sha256:{'b' * 64}")
pending_path.write_text(pending_text)
pending_path.chmod(0o600)
host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-worker@blue.service"})
before_pending = pending_path.read_bytes()
before_current = (state / "current").read_bytes()
before_route = Path(config["active_route"]).resolve()
expect_error(config, lock, host, "migration observation must be explicitly classified")
assert pending_path.read_bytes() == before_pending
assert (state / "current").read_bytes() == before_current
assert Path(config["active_route"]).resolve() == before_route
assert host.calls == []
t.cleanup()

# A separately established no-effect observation can reconcile through the
# D5 recovery entrypoint after the release-bound backup comparison succeeds.
# This is a unit simulation; guest execution is recorded separately.
t, root, config, lock, releases, routes, state, _ = fixture(phase="migration_running")
pending_path = Path(config["pending"])
pending_text = pending_path.read_text().replace("strategy=blue-green", "strategy=native")
pending_text = pending_text.replace("migration=unchanged", "migration=approved_expand_contract")
pending_text = pending_text.replace("backup_verified=false", "backup_verified=true")
pending_text = pending_text.replace("migration_approval=none", f"migration_approval=expand-contract {'c' * 40} sha256:{'b' * 64}")
pending_path.write_text(pending_text)
pending_path.chmod(0o600)
config["migration_recovery_enabled"] = True
before_current = (state / "current").read_bytes()
before_route = Path(config["active_route"]).resolve()
comparison = {"database_state": "identical_to_verified_backup", "backup_id": "synthetic-backup",
              "backup_digest": "e" * 64, "schema_live": "f" * 64, "schema_backup": "f" * 64,
              "data_live": "1" * 64, "data_backup": "1" * 64}
original_compare = recovery_module.compare_database_with_backup
recovery_module.compare_database_with_backup = lambda *args: comparison
try:
    result = recovery_module.recovery(config, lock, SimulatedHost(),
                                      migration_observation="transaction_rolled_back")
    assert result.startswith("D5_MIGRATION_RECOVERED_NO_EFFECT")
    assert not pending_path.exists()
    assert (state / "current").read_bytes() == before_current
    assert Path(config["current_link"]).resolve() == releases / "old"
    assert Path(config["active_route"]).resolve() == before_route
    assert list((state / "recovery-history").glob("migration-*.json"))
    assert recovery_module.recovery(config, lock, SimulatedHost()) == "NO_PENDING_D5_TRANSACTION"
finally:
    recovery_module.compare_database_with_backup = original_compare
t.cleanup()

# A crash after the authoritative pending record is durably advanced but
# before unlink is idempotently completed by the next invocation.
t, root, config, lock, releases, routes, state, _ = fixture(phase="migration_running")
pending_path = Path(config["pending"])
pending_text = pending_path.read_text().replace("strategy=blue-green", "strategy=native")
pending_text = pending_text.replace("migration=unchanged", "migration=approved_expand_contract")
pending_text = pending_text.replace("backup_verified=false", "backup_verified=true")
pending_text = pending_text.replace("migration_approval=none", f"migration_approval=expand-contract {'c' * 40} sha256:{'b' * 64}")
pending_path.write_text(pending_text)
pending_path.chmod(0o600)
config["migration_recovery_enabled"] = True
original_compare = recovery_module.compare_database_with_backup
original_atomic = recovery_module.atomic_write
recovery_module.compare_database_with_backup = lambda *args: comparison
def crash_after_pending_advance(path, data, mode=0o600):
    original_atomic(path, data, mode)
    if path == pending_path and b"phase=migration_reconciled_no_effect" in data:
        raise RuntimeError("injected crash after durable D5 phase update")
recovery_module.atomic_write = crash_after_pending_advance
try:
    try:
        recovery_module.recovery(config, lock, SimulatedHost(),
                                 migration_observation="never_started")
        raise AssertionError("injected recovery crash did not fire")
    except RuntimeError as error:
        assert "injected crash" in str(error)
    assert pending_path.exists()
finally:
    recovery_module.atomic_write = original_atomic
try:
    assert recovery_module.recovery(config, lock, SimulatedHost()).startswith(
        "D5_MIGRATION_RECOVERED_NO_EFFECT classification=never_started")
    assert not pending_path.exists()
finally:
    recovery_module.compare_database_with_backup = original_compare
t.cleanup()

# Changed schema/data is never automatically restored or cleared, regardless
# of an operator's no-effect classification.
t, root, config, lock, *_ = fixture(phase="migration_running")
pending_path = Path(config["pending"])
pending_text = pending_path.read_text().replace("strategy=blue-green", "strategy=native")
pending_text = pending_text.replace("migration=unchanged", "migration=approved_expand_contract")
pending_text = pending_text.replace("backup_verified=false", "backup_verified=true")
pending_text = pending_text.replace("migration_approval=none", f"migration_approval=expand-contract {'c' * 40} sha256:{'b' * 64}")
pending_path.write_text(pending_text)
pending_path.chmod(0o600)
config["migration_recovery_enabled"] = True
original_compare = recovery_module.compare_database_with_backup
recovery_module.compare_database_with_backup = lambda *args: {"database_state": "changed_since_verified_backup"}
try:
    try:
        recovery_module.recovery(config, lock, SimulatedHost(),
                                 migration_observation="transaction_rolled_back")
        raise AssertionError("changed database must fail closed")
    except recovery_module.RecoveryError as error:
        assert "database differs from its release-bound backup" in str(error)
    assert pending_path.exists()
finally:
    recovery_module.compare_database_with_backup = original_compare
t.cleanup()

# A migration marker with mismatched release-specific approval fails before
# recovery side effects.
t, root, config, lock, *_ = fixture(phase="migration_complete")
pending_path = Path(config["pending"])
pending_text = pending_path.read_text().replace("strategy=blue-green", "strategy=native")
pending_text = pending_text.replace("migration=unchanged", "migration=approved_expand_contract")
pending_text = pending_text.replace("backup_verified=false", "backup_verified=true")
pending_text = pending_text.replace("migration_approval=none", "migration_approval=expand-contract incorrect sha256:" + "b" * 64)
pending_path.write_text(pending_text)
pending_path.chmod(0o600)
expect_error(config, lock, SimulatedHost(), "authorization does not bind")
t.cleanup()

t, root, config, lock, *_ = fixture()
(Path(config["d5_state_dir"]) / "current").write_text("e" * 40 + " " + "f" * 64)
expect_error(config, lock, SimulatedHost(), "matches neither")
t.cleanup()

t, root, config, lock, releases, *_ = fixture()
outside = root / "outside-release"
outside.mkdir()
Path(config["current_link"]).unlink()
Path(config["current_link"]).symlink_to(outside)
expect_error(config, lock, SimulatedHost(), "canonical release link matches neither")
t.cleanup()

t, root, config, lock, *_ = fixture(route="blue")
host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-worker@blue.service", "nasj-worker@green.service"})
expect_error(config, lock, host, "ownership is ambiguous")
t.cleanup()

# A candidate-current transaction with an approval not bound to the old and
# candidate identities cannot be rolled back automatically.
t, root, config, lock, *_ = fixture(route="blue")
(Path(config["d5_state_dir"]) / "current").write_text(f"{'a' * 40} {'b' * 64}\n")
(Path(config["d5_state_dir"]) / "previous").write_text(str(Path(config["release_root"]) / "old") + "\n")
pending_text = Path(config["pending"]).read_text().replace("migration=unchanged", "migration=approved_expand_contract")
pending_text = pending_text.replace("backup_verified=false", "backup_verified=true").replace("migration_approval=none", "migration_approval=expand-contract wrong-old sha256:" + "b" * 64)
Path(config["pending"]).write_text(pending_text)
candidate_manifest = Path(config["release_root"]) / ("a" * 40) / ".release.json"
candidate_manifest.write_text(json.dumps({"sha": "a" * 40, "worker_protocol": "v1"}))
expect_error(config, lock, SimulatedHost(), "approval does not bind")
t.cleanup()

t, root, config, lock, *_ = fixture()
candidate_digest_path = Path(config["release_root"]) / ("a" * 40) / ".artifact-sha256"
candidate_digest_path.write_text("0" * 64)
expect_error(config, lock, SimulatedHost(), "identity or artifact digest")
t.cleanup()

t, root, config, lock, *_ = fixture()
claim = Path(config["claims_dir"]) / ("a" * 40) / "digest"
claim.unlink()
Path(config["authorization_dir"], "a" * 40).unlink()
expect_error(config, lock, SimulatedHost(), "authorization is missing")
t.cleanup()

# D5 lock contention is rejected; no service state is touched.
t, root, config, lock, *_ = fixture()
fcntl.flock(lock, fcntl.LOCK_UN)
other = os.open(root / "deploy.lock", os.O_RDWR)
fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
try:
    expect_error(config, lock, SimulatedHost(), "lock is occupied")
finally:
    fcntl.flock(other, fcntl.LOCK_UN)
    os.close(other)
t.cleanup()

# With no pending transaction, native remains a no-op. For an explicitly
# blue-green D5 strategy, boot recovery reconstructs volatile slot env files,
# starts only the committed slot, verifies readiness and acquires its worker.
t, root, config, lock, releases, routes, state, journal = fixture(route="green")
Path(config["pending"]).unlink()
Path(journal).parent.mkdir(mode=0o700)
Path(journal).write_text(json.dumps({"phase": "committed", "entries": [{"path": "etc/nasj/activation-strategy"}]}))
Path(journal).chmod(0o600)
deployment_config = root / "deploy.conf"
deployment_config.write_text("ACTIVATION_STRATEGY=native\n")
deployment_config.chmod(0o600)
config["deployment_config"] = str(deployment_config)
native_host = SimulatedHost(active=set())
assert recovery_module.recovery(config, lock, native_host) == "NO_PENDING_D5_TRANSACTION"
assert not any(call[:2] == ["systemctl", "start"] for call in native_host.calls)
assert not any(call and call[0] == "/usr/bin/python3" for call in native_host.calls)
deployment_config.write_text("ACTIVATION_STRATEGY=blue-green\n")
candidate = releases / ("a" * 40)
Path(config["current_link"]).unlink()
Path(config["current_link"]).symlink_to(candidate)
(state / "current").write_text(f"{'a' * 40} {'b' * 64}\n")
active_route = Path(config["active_route"])
active_route.unlink()
active_route.symlink_to(routes / "routes.green.conf")
ports = config["ports"]["green"]
(routes / "routes.green.conf").write_text(
    f"upstream nasj_api {{ server 127.0.0.1:{ports['api']}; }}\n"
    f"upstream nasj_web {{ server 127.0.0.1:{ports['web']}; }}\n"
)
boot_host = SimulatedHost(active=set())
result = recovery_module.recovery(config, lock, boot_host)
assert result.startswith("ACTIVE_BLUE_GREEN_SLOT_RECOVERED slot=green")
assert {"nasj-api@green.service", "nasj-web@green.service", "nasj-worker@green.service"} <= boot_host.units
assert "nasj-api@blue.service" not in boot_host.units and "nasj-web@blue.service" not in boot_host.units
for kind in ("api", "web", "worker"):
    env = Path(config["slot_env_dir"]) / f"{kind}-green.env"
    assert f"RELEASE_PATH={candidate}" in env.read_text()
assert not Path(config["pending"]).exists()
start_stop_calls = [call for call in boot_host.calls if call[:2] in (["systemctl", "start"], ["systemctl", "stop"])]
assert recovery_module.recovery(config, lock, boot_host) == result
assert [call for call in boot_host.calls if call[:2] in (["systemctl", "start"], ["systemctl", "stop"])] == start_stop_calls
t.cleanup()

# A just-started committed slot may need several readiness probes before it is
# healthy. D5 recovery waits within its configured bound instead of failing on
# the first probe.
t, root, config, lock, releases, routes, state, journal = fixture(route="blue", phase="candidate_starting")
host = SimulatedHost(active=set(), readiness_failures=2)
assert recovery_module.recovery(config, lock, host) == "ROLLED_BACK_D5_TRANSACTION"
assert "nasj-api@blue.service" in host.units and "nasj-web@blue.service" in host.units
assert "nasj-worker@blue.service" in host.units
t.cleanup()

# Startup recovery coordinates the existing installation journal before D5
# deployment reconciliation, while using the same already-held lock.
t, root, config, lock, *_ = fixture()
Path(config["pending"]).unlink()
journal = Path(config["install_journal"])
journal.parent.mkdir()
journal.write_text('{"phase":"replacing","entries":[{"path":"etc/nasj/activation-strategy","existed":true}]}')
journal.chmod(0o600)
Path(config["package_transaction"]).write_text("# simulated existing utility")
Path(config["package_transaction"]).chmod(0o755)
host = SimulatedHost()
assert recovery_module.recovery(config, lock, host) == "INSTALLATION_RECOVERED_NO_DEPLOYMENT_PENDING"
assert host.calls[0][:4] == ["/usr/bin/python3", config["package_transaction"], "recover", "--root"]
t.cleanup()

# Pending transactions for the unchanged native strategy are never interpreted
# as blue-green state or silently cleared.
t, root, config, lock, *_ = fixture()
Path(config["pending"]).write_text(Path(config["pending"]).read_text().replace("strategy=blue-green", "strategy=native"))
expect_error(config, lock, SimulatedHost(), "not blue-green")
t.cleanup()

# Even when the previous slot worker remained running across an interrupted
# traffic switch, recovery restores its worker env file so future worker restarts succeed.
t, root, config, lock, releases, routes, state, journal = fixture(route="green", phase="traffic_switched")
host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-worker@blue.service", "nasj-api@green.service", "nasj-web@green.service"})
assert not (Path(config["slot_env_dir"]) / "worker-blue.env").exists()
assert recovery_module.recovery(config, lock, host) == "ROLLED_BACK_D5_TRANSACTION"
assert f"RELEASE_PATH={releases / 'old'}" in (Path(config["slot_env_dir"]) / "worker-blue.env").read_text()
t.cleanup()

# Finalizing a candidate release also ensures all slot env files exist on disk.
t, root, config, lock, releases, routes, state, journal = fixture(route="green", phase="worker_handover_complete")
host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-api@green.service", "nasj-web@green.service", "nasj-worker@green.service"})
assert not (Path(config["slot_env_dir"]) / "worker-green.env").exists()
assert recovery_module.recovery(config, lock, host) == "FINALIZED_D5_TRANSACTION"
for kind in ("api", "web", "worker"):
    assert f"RELEASE_PATH={releases / ('a' * 40)}" in (Path(config["slot_env_dir"]) / f"{kind}-green.env").read_text()
t.cleanup()

# P6-D unit simulations: post-backup application writes, partial_applied with
# explicit operator authorization, completed_unrecorded migration verification,
# and incompatible rollback rejection.
def migration_fixture(strategy="native", phase="migration_running"):
    t, root, config, lock, releases, routes, state, _ = fixture(phase=phase)
    pending_path = Path(config["pending"])
    pending_text = pending_path.read_text().replace("strategy=blue-green", f"strategy={strategy}")
    pending_text = pending_text.replace("migration=unchanged", "migration=approved_expand_contract")
    pending_text = pending_text.replace("backup_verified=false", "backup_verified=true")
    pending_text = pending_text.replace("migration_approval=none", f"migration_approval=expand-contract {'c' * 40} sha256:{'b' * 64}")
    pending_path.write_text(pending_text)
    pending_path.chmod(0o600)
    approvals = root / "approvals"
    approvals.mkdir(mode=0o700)
    config["approvals_dir"] = str(approvals)
    config["migration_recovery_enabled"] = True
    old_scripts = releases / "old/apps/api/scripts"
    old_scripts.mkdir(parents=True)
    (old_scripts / "deploy-check-schema.mjs").write_text("")
    cand_dir = releases / ("a" * 40)
    (cand_dir / "apps/api/scripts").mkdir(parents=True)
    (cand_dir / "apps/api/scripts/deploy-check-schema.mjs").write_text("")
    mig_dir = cand_dir / "apps/api/prisma/migrations/202612040001_test"
    mig_dir.mkdir(parents=True)
    (mig_dir / "migration.sql").write_text("CREATE TABLE public.test_mig(id int);\n")
    return t, root, config, lock, releases, state, pending_path, approvals

# 1. Legitimate post-backup application writes (schema identical, data changed).
t, root, config, lock, releases, state, pending_path, approvals = migration_fixture()
orig_cmp = recovery_module.compare_database_with_backup
orig_insp = recovery_module.inspect_prisma_migrations
recovery_module.compare_database_with_backup = lambda *a: {
    "database_state": "changed_since_verified_backup", "backup_id": "b-app", "backup_digest": "e" * 64,
    "schema_live": "s1", "schema_backup": "s1", "data_live": "d2", "data_backup": "d1",
}
recovery_module.inspect_prisma_migrations = lambda *a: {"expected": {}, "unresolved": [], "completed": {"m0": "sum0"}, "public_tables": 146}
try:
    res = recovery_module.recovery(config, lock, SimulatedHost(), migration_observation="post_backup_app_writes")
    assert res == "D5_MIGRATION_RECOVERED_NO_EFFECT classification=post_backup_app_writes backup_id=b-app"
    assert not pending_path.exists()
finally:
    recovery_module.compare_database_with_backup = orig_cmp
    recovery_module.inspect_prisma_migrations = orig_insp
t.cleanup()

# 2. Partial migration requires both root-owned .reconcile approval and 0 unresolved rows.
t, root, config, lock, releases, state, pending_path, approvals = migration_fixture()
orig_cmp = recovery_module.compare_database_with_backup
orig_insp = recovery_module.inspect_prisma_migrations
recovery_module.compare_database_with_backup = lambda *a: {
    "database_state": "changed_since_verified_backup", "backup_id": "b-part", "backup_digest": "e" * 64,
    "schema_live": "s2", "schema_backup": "s1", "data_live": "d1", "data_backup": "d1",
}
recovery_module.inspect_prisma_migrations = lambda *a: {"expected": {}, "unresolved": ["202612040001_test"], "completed": {}, "public_tables": 147}
try:
    expect_error(config, lock, SimulatedHost(), "operator reconciliation approval is missing", migration_observation="partial_applied")
    rec_file = approvals / f"{'a' * 40}.reconcile"
    rec_file.write_text(f"reconcile partial_applied {'c' * 40} sha256:{'b' * 64}\n")
    rec_file.chmod(0o600)
    expect_error(config, lock, SimulatedHost(), "unresolved failed migration row remains", migration_observation="partial_applied")
    recovery_module.inspect_prisma_migrations = lambda *a: {"expected": {}, "unresolved": [], "completed": {}, "public_tables": 146}
    res = recovery_module.recovery(config, lock, SimulatedHost(), migration_observation="partial_applied")
    assert res == "D5_MIGRATION_RECOVERED_PARTIAL classification=partial_applied backup_id=b-part"
    assert not pending_path.exists()
finally:
    recovery_module.compare_database_with_backup = orig_cmp
    recovery_module.inspect_prisma_migrations = orig_insp
t.cleanup()

# 3. Completed migration before durable phase recording verifies checksum + _prisma_migrations + schema.
t, root, config, lock, releases, state, pending_path, approvals = migration_fixture()
import hashlib as _hl
expected_mig_sum = _hl.sha256((releases / ("a" * 40) / "apps/api/prisma/migrations/202612040001_test/migration.sql").read_bytes()).hexdigest()
orig_insp = recovery_module.inspect_prisma_migrations
orig_bak = recovery_module.release_bound_backup
recovery_module.release_bound_backup = lambda *a: ({"id": "b-comp", "sha256": "e" * 64}, root / "dummy")
recovery_module.inspect_prisma_migrations = lambda *a: {
    "expected": {"202612040001_test": "wrong"}, "unresolved": [], "completed": {"202612040001_test": expected_mig_sum}, "public_tables": 147,
}
try:
    # Real checksum from release must match completed row; force mismatch in completed to test rejection.
    recovery_module.inspect_prisma_migrations = lambda *a: {
        "expected": {"202612040001_test": expected_mig_sum}, "unresolved": [], "completed": {"202612040001_test": "0" * 64}, "public_tables": 147,
    }
    expect_error(config, lock, SimulatedHost(), "checksum mismatch", migration_observation="completed_unrecorded")
    recovery_module.inspect_prisma_migrations = lambda *a: {
        "expected": {"202612040001_test": expected_mig_sum}, "unresolved": [], "completed": {"202612040001_test": expected_mig_sum}, "public_tables": 147,
    }
    host = SimulatedHost(active={"nasj-api.service", "nasj-web.service", "nasj-worker.service"})
    res = recovery_module.recovery(config, lock, host, migration_observation="completed_unrecorded")
    assert res == f"D5_MIGRATION_COMPLETED_AND_ACTIVATED sha={'a' * 40} migrations=1 backup_id=b-comp"
    assert not pending_path.exists()
    assert Path(config["current_link"]).resolve() == (releases / ("a" * 40)).resolve()
    assert (state / "current").read_text().strip() == f"{'a' * 40} {'b' * 64}"
finally:
    recovery_module.inspect_prisma_migrations = orig_insp
    recovery_module.release_bound_backup = orig_bak
t.cleanup()

# 4. Incompatible rollback rejection (rollback_compatible=false and old schema check failure).
t, root, config, lock, releases, routes, state, _ = fixture(route="green", phase="traffic_switched")
cand_manifest_path = releases / ("a" * 40) / ".release.json"
cand_manifest_path.write_text(json.dumps({"sha": "a" * 40, "worker_protocol": "v1", "rollback_compatible": False}))
host = SimulatedHost(active={"nasj-api@blue.service", "nasj-web@blue.service", "nasj-worker@blue.service"})
before_calls = list(host.calls)
expect_error(config, lock, host, "INCOMPATIBLE_ROLLBACK_REJECTED")
assert not any(c[:2] == ["systemctl", "start"] for c in host.calls)
assert Path(config["active_route"]).resolve() == routes / "routes.green.conf"
t.cleanup()

# A lifecycle transaction must bind both paths and the digest to the
# committed release. An unrecognized source/target pair cannot reach systemd.
t, root, config, lock, releases, routes, state, _ = fixture()
with t:
    release = releases / ("a" * 40)
    pending = state / "pending"
    pending.write_text(
        f"{release}\n{release}\nstrategy=native\nphase=lifecycle_worker\n"
        f"sha={release.name}\ndigest=sha256:{'b' * 64}\nmigration=unchanged\n"
        "source_slot=blue\ntarget_slot=native\n"
    )
    host = SimulatedHost()
    with patch.object(recovery_module, "lifecycle_release", return_value=(release, "b" * 64)):
        with patch.object(recovery_module, "lifecycle_transition", return_value="restored") as restore:
            assert recovery_module.recovery(config, lock, host) == "restored"
            assert restore.call_args.args[3:5] == ("blue", "native")
            assert restore.call_args.kwargs["recover"]
        original = pending.read_text()
        for changed in (original.replace("source_slot=blue", "source_slot=green").replace(
                "target_slot=native", "target_slot=blue"), original.replace("b" * 64, "d" * 64)):
            pending.write_text(changed)
            expect_error(config, lock, host, "does not match the committed release")
            assert pending.read_text() == changed
    os.close(lock)

print("PASS D5 recovery mocked-service fault simulations: finalize/rollback, fail-closed states, D5 lock, install journal coordination, idempotent repeat; no guest reboot qualification")
