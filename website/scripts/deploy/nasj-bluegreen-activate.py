#!/usr/bin/env python3
"""D5 activation adapter P3. D5 retains authorization, lock, pending and final state."""
from __future__ import annotations
import fcntl, hashlib, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

SHA = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"^[0-9a-f]{64}$")

class AdapterError(RuntimeError): pass

def run(argv, *, timeout=15, check=True):
    p = subprocess.run(argv, text=True, capture_output=True, timeout=timeout)
    if check and p.returncode:
        raise AdapterError(f"{argv[0]} failed ({p.returncode}): {(p.stderr or p.stdout).strip()[-300:]}")
    return p

def atomic(path: Path, data: bytes, mode=0o600):
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(name, path)
        d = os.open(path.parent, os.O_DIRECTORY)
        try: os.fsync(d)
        finally: os.close(d)
    finally:
        if os.path.exists(name): os.unlink(name)

def load_config(path):
    st = path.lstat()
    if path.is_symlink() or st.st_uid != 0 or st.st_mode & 0o077:
        raise AdapterError("adapter config must be root-owned mode 0600")
    c = json.loads(path.read_text())
    required = ("release_root", "pending", "routes_dir", "active_route", "nginx_config", "nginx_bin", "ready_timeout", "drain_timeout", "runtime_env")
    if any(not isinstance(c.get(k), str) or not c[k].startswith("/") for k in required if k not in ("ready_timeout", "drain_timeout")):
        raise AdapterError("invalid adapter config")
    return c

def parse_pending(path, owner_uid=0):
    st = path.lstat()
    if path.is_symlink() or st.st_uid != owner_uid or st.st_mode & 0o022:
        raise AdapterError("unsafe D5 pending transaction")
    lines = path.read_text().splitlines()
    if len(lines) < 6 or not lines[0].startswith("/") or not lines[1].startswith("/"):
        raise AdapterError("invalid D5 pending transaction")
    fields = dict(x.split("=", 1) for x in lines[2:] if "=" in x)
    if fields.get("strategy") != "blue-green" or fields.get("phase") != "activating":
        raise AdapterError("D5 transaction is not an authorized blue-green activation")
    return lines[0], lines[1], fields

def record_phase(pending: Path, old: str, candidate: str, fields: dict, phase: str):
    fields["phase"] = phase
    data = f"{old}\n{candidate}\n" + "".join(f"{k}={v}\n" for k,v in fields.items())
    atomic(pending, data.encode())

def release_ok(path, sha, digest, owner_uid=0):
    if path.is_symlink() or not path.is_dir(): raise AdapterError("candidate release missing or symlinked")
    st = path.stat()
    if st.st_uid != owner_uid or st.st_mode & 0o022: raise AdapterError("candidate release ownership/mode is unsafe")
    manifest = json.loads((path / ".release.json").read_text())
    actual = (path / ".artifact-sha256").read_text().strip()
    if manifest.get("sha") != sha or actual != digest: raise AdapterError("candidate release identity/digest mismatch")
    return manifest

def worker_protocol_compatible(old_path: Path, candidate_path: Path, old_manifest: dict, candidate_manifest: dict) -> bool:
    old_protocol=old_manifest.get("worker_protocol")
    new_protocol=candidate_manifest.get("worker_protocol")
    # Compatibility must be an explicit release-bound contract. Similar job
    # entrypoints or dependency lockfiles do not prove transitive behavior.
    return bool(
        isinstance(old_protocol, str)
        and len(old_protocol) <= 64
        and re.fullmatch(r"(?:[a-z][a-z0-9.-]*-)?v[1-9][0-9]*", old_protocol)
        and old_protocol == new_protocol
    )

def active_worker(run_cmd, legacy: str) -> str:
    units=(legacy,"nasj-worker@blue.service","nasj-worker@green.service")
    active=[unit for unit in units if run_cmd(["systemctl","is-active","--quiet",unit],check=False).returncode==0]
    if len(active)!=1:
        raise AdapterError(f"singleton worker ownership is ambiguous: {active}")
    return active[0]

def nginx_workers(pid_file, run_cmd=run):
    try: master=int(Path(pid_file).read_text().strip())
    except (OSError,ValueError) as e: raise AdapterError("cannot identify nginx master generation") from e
    p=run_cmd(["ps","-o","pid=","--ppid",str(master)],check=False)
    return {int(x) for x in p.stdout.split() if x.isdigit()}

def drain_workers(pids, seconds, run_cmd=run, sleep=time.sleep):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        alive={p for p in pids if Path(f"/proc/{p}").exists()}
        if not alive: return {"expired":False,"remaining":[]}
        sleep(min(.2,max(0,deadline-time.monotonic())))
    return {"expired":True,"remaining":sorted(p for p in pids if Path(f"/proc/{p}").exists())}

def wait_inactive(unit, timeout, run_cmd=run):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if run_cmd(["systemctl","is-active","--quiet",unit],check=False).returncode != 0: return
        time.sleep(.2)
    raise AdapterError(f"worker shutdown timed out: {unit}")

def activate(old, candidate, sha, digest, lock_fd, config, *, run_cmd=run, allow_completion=False):
    try: fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e: raise AdapterError("D5 lock descriptor is not held") from e
    pending = Path(config["pending"])
    owner_uid=config.get("owner_uid",0)
    tx_old, tx_candidate, fields = parse_pending(pending,owner_uid)
    if tx_old != old or tx_candidate != candidate or fields.get("sha") != sha or fields.get("digest") != f"sha256:{digest}":
        raise AdapterError("D5 pending transaction does not authorize candidate")
    root = Path(config["release_root"]).resolve()
    rel = Path(candidate)
    if rel.parent.resolve() != root or rel.name != sha or not SHA.fullmatch(sha) or not DIGEST.fullmatch(digest):
        raise AdapterError("candidate path is outside immutable release root")
    manifest=release_ok(rel, sha, digest,owner_uid)
    routes = Path(config["routes_dir"]); active_link = Path(config["active_route"])
    if active_link.is_symlink():
        current = active_link.resolve()
        active_slot = "blue" if "blue" in current.name else "green"
    else:
        active_slot = config.get("initial_slot", "blue")
    if active_slot not in ("blue", "green"): raise AdapterError("cannot determine active slot")
    slot = "green" if active_slot == "blue" else "blue"
    fields["active_slot"]=active_slot
    fields["candidate_slot"]=slot
    record_phase(pending,old,candidate,fields,"activation_preparing")
    ports = config.get("ports", {"blue":{"api":3101,"web":3100},"green":{"api":3103,"web":3102}})[slot]
    envdir = Path(config.get("slot_env_dir", "/run/nasj-bluegreen")); envdir.mkdir(parents=True, exist_ok=True)
    for kind in ("api", "web", "worker"):
        env = f"RUNTIME_ENV={config['runtime_env']}\nRELEASE_PATH={candidate}\n"
        if kind != "worker":
            env += f"{kind.upper()}_PORT={ports[kind]}\n"
        if kind == "web":
            env += f"API_INTERNAL_URL=http://127.0.0.1:{ports['api']}\n"
        atomic(envdir / f"{kind}-{slot}.env", env.encode())
    switched = False; worker_old=config.get("legacy_worker_unit","nasj-worker.service"); worker_new=f"nasj-worker@{slot}.service"
    worker_owner=active_worker(run_cmd,worker_old)
    worker_stopped=False; worker_new_started=False
    old_route = active_link.resolve() if active_link.exists() else None
    route_file = routes / f"routes.{slot}.conf"
    route_file.write_text(f"upstream nasj_api {{ server 127.0.0.1:{ports['api']}; }}\nupstream nasj_web {{ server 127.0.0.1:{ports['web']}; }}\n")
    os.chmod(route_file, 0o644)
    try:
        record_phase(pending, old, candidate, fields, "candidate_starting")
        run_cmd(["systemctl","start",f"nasj-api@{slot}.service",f"nasj-web@{slot}.service"])
        deadline=time.monotonic()+int(config.get("ready_timeout",45))
        record_phase(pending, old, candidate, fields, "candidate_ready_check")
        while time.monotonic()<deadline:
            a=run_cmd(["curl","-fsS","--max-time","2",f"http://127.0.0.1:{ports['api']}/api/health/ready"],check=False)
            w=run_cmd(["curl","-fsS","--max-time","2","-o","/dev/null",f"http://127.0.0.1:{ports['web']}/"],check=False)
            if a.returncode==0 and w.returncode==0: break
            time.sleep(.25)
        else: raise AdapterError("candidate private readiness timed out")
        old_workers=nginx_workers(config.get("nginx_pid_file","/run/nginx.pid"),run_cmd)
        record_phase(pending, old, candidate, fields, "route_validation")
        run_cmd([config["nginx_bin"],"-t","-c",config["nginx_config"]])
        record_phase(pending, old, candidate, fields, "route_switching")
        tmp=routes / f".routes.active.{os.getpid()}"
        tmp.symlink_to(route_file)
        os.replace(tmp,active_link); switched=True
        record_phase(pending, old, candidate, fields, "traffic_switched")
        run_cmd(["systemctl","reload",config.get("nginx_unit","nginx.service")])
        drain=drain_workers(old_workers,int(config.get("drain_timeout",30)),run_cmd)
        fields["drain_expired"]="true" if drain["expired"] else "false"
        fields["drain_remaining"]=json.dumps(drain["remaining"],separators=(",",":"))
        record_phase(pending,old,candidate,fields,"drain_complete" if not drain["expired"] else "drain_expired")
        if drain["expired"]: raise AdapterError("old nginx generation drain expired; old slot retained")
        old_manifest=json.loads((Path(old)/".release.json").read_text())
        if not worker_protocol_compatible(Path(old),rel,old_manifest,manifest):
            raise AdapterError("worker protocol compatibility is unproven")
        record_phase(pending,old,candidate,fields,"worker_stopping")
        # systemctl may have stopped the process even when it reports an error
        # or our bounded postcondition check times out. Mark ownership as
        # potentially transferred before invoking the external side effect so
        # the failure path always attempts to restore the former owner.
        worker_stopped=True
        run_cmd(["systemctl","stop",worker_owner]); wait_inactive(worker_owner,int(config.get("worker_stop_timeout",30)),run_cmd)
        record_phase(pending,old,candidate,fields,"worker_stopped")
        run_cmd(["systemctl","start",worker_new])
        if run_cmd(["systemctl","is-active","--quiet",worker_new],check=False).returncode:
            raise AdapterError("candidate singleton worker did not become active")
        worker_new_started=True
        record_phase(pending,old,candidate,fields,"worker_handover_complete")
        record_phase(pending,old,candidate,fields,"old_slot_retiring")
        run_cmd(["systemctl","stop",f"nasj-api@{active_slot}.service",f"nasj-web@{active_slot}.service"])
        record_phase(pending,old,candidate,fields,"activation_complete")
        if not allow_completion or config.get("p4_complete") is not True:
            raise AdapterError("P4 completion is not enabled by the installed D5 package")
        return slot
    except Exception:
        # Restore exactly the worker that owned the singleton lease before
        # activation. Never start a legacy worker alongside an active slot worker.
        if worker_new_started or run_cmd(["systemctl","is-active","--quiet",worker_new],check=False).returncode==0:
            run_cmd(["systemctl","stop",worker_new],check=False)
            try: wait_inactive(worker_new,int(config.get("worker_stop_timeout",30)),run_cmd)
            except AdapterError: raise
        if worker_stopped and run_cmd(["systemctl","is-active","--quiet",worker_owner],check=False).returncode!=0:
            run_cmd(["systemctl","start",worker_owner])
            if run_cmd(["systemctl","is-active","--quiet",worker_owner],check=False).returncode:
                raise AdapterError("previous singleton worker could not be restored")
        if switched:
            if old_route:
                # A phase write can lag a stop operation. Restart and privately
                # verify the old slot before any rollback route points at it.
                for kind in ("api","web"):
                    unit=f"nasj-{kind}@{active_slot}.service"
                    if run_cmd(["systemctl","is-active","--quiet",unit],check=False).returncode:
                        continue
                    run_cmd(["systemctl","start",unit])
                old_ports=config.get("ports", {"blue":{"api":3101,"web":3100},"green":{"api":3103,"web":3102}})[active_slot]
                if run_cmd(["curl","-fsS","--max-time","2",f"http://127.0.0.1:{old_ports['api']}/api/health/ready"],check=False).returncode or run_cmd(["curl","-fsS","--max-time","2","-o","/dev/null",f"http://127.0.0.1:{old_ports['web']}/"],check=False).returncode:
                    raise AdapterError("previous slot is not privately ready; refusing rollback route")
                tmp=routes / f".routes.rollback.{os.getpid()}"; tmp.symlink_to(old_route); os.replace(tmp,active_link)
                run_cmd([config["nginx_bin"],"-t","-c",config["nginx_config"]])
                run_cmd(["systemctl","reload",config.get("nginx_unit","nginx.service")])
            record_phase(pending,old,candidate,fields,"adapter_rolled_back")
        run_cmd(["systemctl","stop",f"nasj-api@{slot}.service",f"nasj-web@{slot}.service"],check=False)
        raise

def completion_authorized(config):
    """Completion is opt-in through the root-owned D5 adapter configuration."""
    return config.get("p4_complete") is True

def main(argv):
    if len(argv)!=7 or argv[1]!="activate": raise AdapterError("usage: adapter activate OLD CANDIDATE SHA DIGEST LOCK_FD")
    _,_,old,candidate,sha,digest,fd=argv
    c=load_config(Path("/etc/nasj/bluegreen/adapter.json"))
    if os.geteuid()!=0: raise AdapterError("must run as root")
    slot=activate(old,candidate,sha,digest,int(fd),c,allow_completion=completion_authorized(c))
    print(f"BLUE_GREEN_ACTIVATED slot={slot}")

if __name__=="__main__":
    try: main(sys.argv); raise SystemExit(0)
    except (AdapterError,OSError,ValueError,KeyError,json.JSONDecodeError,subprocess.SubprocessError) as e:
        print(f"BLUE_GREEN_FAILED: {e}",file=sys.stderr); raise SystemExit(1)
