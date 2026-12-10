#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
source_root=$(cd "$(dirname "$0")" && pwd)
repo_root=$(cd "$source_root/../../.." && pwd)
if [[ ${1:-} == --check-package ]]; then
  for f in adapter.json nginx-blue-green.conf recovery-guard.sh nasj-api@.service nasj-web@.service nasj-worker@.service nasj-bluegreen-api nasj-bluegreen-web nasj-bluegreen-worker nasj-bluegreen-recover.service; do
    [[ -f $source_root/$f && ! -L $source_root/$f ]] || { echo "PACKAGE_INCOMPLETE: $f" >&2; exit 1; }
  done
  [[ -f $repo_root/scripts/deploy/nasj-bluegreen-activate.py && -f $repo_root/scripts/deploy/deploy.sh ]] || { echo 'PACKAGE_INCOMPLETE: D5 adapter sources missing' >&2; exit 1; }
  [[ -f $repo_root/scripts/deploy/nasj-bluegreen-recover.py && ! -L $repo_root/scripts/deploy/nasj-bluegreen-recover.py ]] || { echo 'PACKAGE_INCOMPLETE: D5 recovery source missing' >&2; exit 1; }
  [[ -f $source_root/package-transaction.py && ! -L $source_root/package-transaction.py ]] || { echo 'PACKAGE_INCOMPLETE: package recovery utility missing' >&2; exit 1; }
  python3 - "$source_root/adapter.json" <<'PY'
import json,sys
c=json.load(open(sys.argv[1]))
assert c.get('p4_complete') is False
assert c.get('ports') == {'blue':{'api':3101,'web':3100},'green':{'api':3103,'web':3102}}
assert c.get('drain_timeout') == 30 and c.get('worker_stop_timeout') == 30
PY
  echo PACKAGE_VALID
  exit 0
fi
[[ $# == 0 || ( $# == 1 && $1 == --rollback ) ]] || { echo 'usage: install.sh [--check-package|--rollback]' >&2; exit 2; }
[[ $EUID == 0 || ${NASJ_INSTALL_TEST_MODE:-} == true ]] || { echo 'must run as root' >&2; exit 1; }
root=${NASJ_INSTALL_ROOT:-}
path() { printf '%s%s' "$root" "$1"; }
# Test root redirection is for isolated filesystem tests only.
[[ -z $root || ${NASJ_INSTALL_TEST_MODE:-} == true ]] || { echo 'refusing redirected install outside test mode' >&2; exit 1; }
package_files=(adapter.json nginx-blue-green.conf recovery-guard.sh nasj-api@.service nasj-web@.service nasj-worker@.service nasj-bluegreen-api nasj-bluegreen-web nasj-bluegreen-worker nasj-bluegreen-recover.service)
for f in "${package_files[@]}"; do [[ -f $source_root/$f && ! -L $source_root/$f ]] || { echo "PACKAGE_INCOMPLETE: $f" >&2; exit 1; }; done
[[ -f $repo_root/scripts/deploy/nasj-bluegreen-activate.py && -f $repo_root/scripts/deploy/deploy.sh ]] || { echo 'PACKAGE_INCOMPLETE: D5 adapter sources missing' >&2; exit 1; }
[[ -f $repo_root/scripts/deploy/nasj-bluegreen-recover.py && ! -L $repo_root/scripts/deploy/nasj-bluegreen-recover.py ]] || { echo 'PACKAGE_INCOMPLETE: D5 recovery source missing' >&2; exit 1; }
[[ -f $source_root/package-transaction.py && ! -L $source_root/package-transaction.py ]] || { echo 'PACKAGE_INCOMPLETE: package recovery utility missing' >&2; exit 1; }
python3 - "$source_root/adapter.json" <<'PY'
import json,sys
c=json.load(open(sys.argv[1]))
assert c.get('p4_complete') is False
assert c.get('ports') == {'blue':{'api':3101,'web':3100},'green':{'api':3103,'web':3102}}
assert c.get('drain_timeout') == 30 and c.get('worker_stop_timeout') == 30
PY
for cmd in install systemctl nginx df find flock python3 ss grep awk stat systemd-analyze; do command -v "$cmd" >/dev/null || { echo "missing dependency: $cmd" >&2; exit 1; }; done
etc=$(path /etc/nasj); state=$(path /var/lib/nasj-deploy); releases=$(path /srv/nasj-releases); systemd=$(path /etc/systemd/system)
[[ -d $etc && -d $state && -d $releases && -x $(path /usr/local/sbin/nasj-deploy) ]] || { echo 'D5 installation not found' >&2; exit 1; }
expected_uid=${NASJ_INSTALL_TEST_UID:-0}
[[ $(stat -c '%u:%a' "$etc") == "$expected_uid:711" && $(stat -c '%u:%a' "$state") == "$expected_uid:700" && $(stat -c '%u:%a' "$releases") == "$expected_uid:755" ]] || { echo 'unsafe D5 directory permissions' >&2; exit 1; }
exec 9>"$state/deploy.lock"; flock -n 9 || { echo 'D5 deployment lock busy' >&2; exit 1; }
[[ $(stat -c '%u:%a' "$state/deploy.lock") == "$expected_uid:600" ]] || { echo 'unsafe D5 deployment lock ownership or permissions' >&2; exit 1; }
[[ ! -e $state/pending && ! -e $state/migration.pending && ! -e $state/recovery.pending && ! -e $state/pending.recovery ]] || { echo 'D5 recovery/migration pending' >&2; exit 1; }
tx=$repo_root/infrastructure/production/blue-green/package-transaction.py
txroot=${root:-/}
txjournal=$state/bluegreen-install/install-transaction.json
# A prior interrupted file transaction is recovered only while holding D5's lock.
if [[ -f $txjournal ]]; then python3 "$tx" recover --root "$txroot"; fi
# D5 reads its effective strategy from deploy.conf. Preserve the installed
# adapter configuration when that strategy is already operational.
effective_strategy=$(python3 - "$etc/deploy.conf" "$expected_uid" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
if not path.exists() and not path.is_symlink():
    print("native")
    sys.exit(0)
info = path.stat()
if path.is_symlink() or not path.is_file() or info.st_uid != int(sys.argv[2]) or info.st_mode & 0o077:
    sys.exit("Unsafe D5 deployment configuration")
values = [line.partition("=")[2] for line in path.read_text().splitlines()
          if line.startswith("ACTIVATION_STRATEGY=")]
if len(values) > 1 or (values and values[0] not in {"native", "blue-green"}):
    sys.exit("Invalid D5 activation strategy")
print(values[0] if values else "native")
PY
)
if [[ ${1:-} == --rollback ]]; then
  [[ $effective_strategy == native ]] || { echo "Fall back to native before rolling package files back" >&2; exit 1; }
  [[ -f $txjournal ]] || { echo 'INSTALL_ROLLBACK_UNAVAILABLE' >&2; exit 1; }
  recovery_before=$(python3 - "$txjournal" <<'PY'
import json,sys
print(json.load(open(sys.argv[1])).get('recovery_enabled_before','disabled'))
PY
)
  python3 "$tx" rollback --root "$txroot"
  if [[ -z $root ]]; then
    nginx -t
    systemctl daemon-reload
    if [[ $recovery_before == enabled ]]; then systemctl enable nasj-bluegreen-recover.service; else systemctl disable nasj-bluegreen-recover.service >/dev/null 2>&1 || true; fi
  fi
  exit 0
fi
[[ -L $(path /srv/nasj) && -d $(readlink -f "$(path /srv/nasj)") && -f $state/current && -f $state/previous ]] || { echo 'D5 release/rollback state incomplete' >&2; exit 1; }
if [[ $effective_strategy == native ]]; then
  for port in 3100 3101 3102 3103; do ! ss -H -lnt "sport = :$port" | grep -q . || { echo "slot port $port is occupied" >&2; exit 1; }; done
elif [[ -z $root ]]; then
  python3 - <<'PYTHON'
import re
import subprocess
import sys
from pathlib import Path

route = Path("/etc/nasj/blue-green/routes.active.conf")
routes = route.parent / "routes"
selected = next((slot for slot in ("blue", "green")
                 if route.is_symlink() and route.resolve() == routes / f"routes.{slot}.conf"), None)
if selected is None:
    sys.exit("Unknown active route")

def output(*args):
    return subprocess.check_output(args, text=True).strip()

for slot, api, web in (("blue", 3101, 3100), ("green", 3103, 3102)):
    for kind, port in (("api", api), ("web", web)):
        listeners = output("ss", "-H", "-lntp", f"sport = :{port}").splitlines()
        if slot != selected:
            if listeners:
                sys.exit(f"Inactive slot port {port} is occupied")
            continue
        unit = f"nasj-{kind}@{slot}.service"
        group = output("systemctl", "show", "--value", "--property=ControlGroup", unit)
        for listener in listeners:
            pids = re.findall(r"pid=(\d+)", listener)
            if "127.0.0.1:" + str(port) not in listener or not group or not pids or any(
                not any(line.partition("::")[2] == group
                        for line in Path(f"/proc/{pid}/cgroup").read_text().splitlines())
                for pid in pids
            ):
                sys.exit(f"Unexpected listener on active slot port {port}")
        if not listeners:
            sys.exit(f"Active slot port {port} has no listener")
PYTHON
fi
read -r free _ < <(df -Pk "$releases" | awk 'NR==2{print $4, $2}'); (( free > 5242880 )) || { echo 'insufficient release storage' >&2; exit 1; }
inodes=$(df -Pi "$releases" | awk 'NR==2{print $4}'); (( inodes > 10000 )) || { echo 'insufficient release inodes' >&2; exit 1; }
# Build the complete target-to-source tree before changing any installed package file.
stage=$(mktemp -d); list=$(mktemp); trap 'rm -rf "$stage"; rm -f "$list"' EXIT
map_file() { local target=$1 source=$2; mkdir -p "$stage/$(dirname "$target")"; install -m 0644 "$source" "$stage/$target"; printf '%s\n' "$target" >> "$list"; }
map_file usr/local/libexec/nasj-bluegreen-activate "$repo_root/scripts/deploy/nasj-bluegreen-activate.py"; chmod 0755 "$stage/usr/local/libexec/nasj-bluegreen-activate"
map_file usr/local/sbin/nasj-deploy "$repo_root/scripts/deploy/deploy.sh"; chmod 0755 "$stage/usr/local/sbin/nasj-deploy"
map_file usr/local/libexec/nasj-bluegreen-recovery-guard "$source_root/recovery-guard.sh"; chmod 0755 "$stage/usr/local/libexec/nasj-bluegreen-recovery-guard"
map_file usr/local/libexec/nasj-bluegreen-recover.py "$repo_root/scripts/deploy/nasj-bluegreen-recover.py"; chmod 0755 "$stage/usr/local/libexec/nasj-bluegreen-recover.py"
map_file usr/local/libexec/nasj-package-transaction.py "$source_root/package-transaction.py"; chmod 0755 "$stage/usr/local/libexec/nasj-package-transaction.py"
if [[ $effective_strategy == native ]]; then
  map_file etc/nasj/bluegreen/adapter.json "$source_root/adapter.json"
  chmod 0600 "$stage/etc/nasj/bluegreen/adapter.json"
fi
map_file etc/nasj/bluegreen/nginx-blue-green.conf.example "$source_root/nginx-blue-green.conf"
for f in nasj-api@.service nasj-web@.service nasj-worker@.service nasj-bluegreen-recover.service; do map_file "etc/systemd/system/$f" "$source_root/$f"; done
for f in nasj-bluegreen-api nasj-bluegreen-web nasj-bluegreen-worker; do map_file "usr/local/libexec/$f" "$source_root/$f"; chmod 0755 "$stage/usr/local/libexec/$f"; done
strategy=$(path /etc/nasj/activation-strategy)
if [[ -e $strategy ]]; then cp -p "$strategy" "$stage/etc/nasj/activation-strategy"; else printf 'native\n' > "$stage/etc/nasj/activation-strategy"; chmod 0600 "$stage/etc/nasj/activation-strategy"; fi
printf '%s\n' etc/nasj/activation-strategy >> "$list"
if [[ -n ${NASJ_INSTALL_FAIL_AT:-} ]]; then fail=(--fail-at "$NASJ_INSTALL_FAIL_AT"); else fail=(); fi
if [[ -n ${NASJ_INSTALL_CRASH_AT:-} ]]; then crash=(--crash-at "$NASJ_INSTALL_CRASH_AT"); else crash=(); fi
if [[ ${NASJ_INSTALL_TEST_MODE:-} == true ]]; then owner_args=(--owner-uid "$expected_uid" --owner-gid "$(id -g)"); else owner_args=(); fi
recovery_was_enabled=disabled
if [[ -z $root ]]; then
  systemctl is-enabled --quiet nasj-bluegreen-recover.service && recovery_was_enabled=enabled || true
fi
recovery_args=()
if [[ -z $root ]]; then recovery_args=(--recovery-enabled-before "$recovery_was_enabled"); fi
python3 "$tx" apply --root "$txroot" --source "$stage" --files "$list" "${fail[@]}" "${crash[@]}" "${owner_args[@]}" "${recovery_args[@]}"
transaction_applied=true
rollback_failed_install() {
  local rc=$?
  if (( rc != 0 )) && [[ ${transaction_applied:-false} == true ]]; then
    python3 "$tx" rollback --root "$txroot" || { echo 'INSTALL_ROLLBACK_FAILED: preserve D5 lock and journal for operator recovery' >&2; exit 70; }
    if [[ -z $root ]]; then
      nginx -t || { echo 'RESTORED_NGINX_VALIDATION_FAILED' >&2; exit 71; }
      restored_units=()
      for f in nasj-api@.service nasj-web@.service nasj-worker@.service nasj-bluegreen-recover.service; do
        [[ ! -f $(path "/etc/systemd/system/$f") ]] || restored_units+=("$(path "/etc/systemd/system/$f")")
      done
      if ((${#restored_units[@]})) && ! systemd-analyze verify "${restored_units[@]}"; then echo 'RESTORED_UNIT_VALIDATION_FAILED' >&2; exit 71; fi
      systemctl daemon-reload || { echo 'RESTORED_SYSTEMD_RELOAD_FAILED' >&2; exit 71; }
      if [[ $recovery_was_enabled == enabled ]]; then systemctl enable nasj-bluegreen-recover.service; else systemctl disable nasj-bluegreen-recover.service >/dev/null 2>&1 || true; fi
    fi
  fi
  rm -rf "$stage"; rm -f "$list"
}
trap rollback_failed_install EXIT
if [[ ${NASJ_INSTALL_FAIL_VALIDATE:-} == true ]]; then
  python3 "$tx" rollback --root "$txroot"
  echo 'POST_INSTALL_VALIDATION_FAILED' >&2; exit 1
fi
python3 - "$txroot" "$effective_strategy" "$expected_uid" <<'PY'
import json,sys
from pathlib import Path
r=Path(sys.argv[1])
adapter=r/'etc/nasj/bluegreen/adapter.json'
assert adapter.is_file() and not adapter.is_symlink()
info=adapter.stat()
assert info.st_uid == int(sys.argv[3]) and not info.st_mode & 0o077
c=json.loads(adapter.read_text())
assert c['p4_complete'] is (sys.argv[2] == 'blue-green')
if sys.argv[2] == 'native':
    assert (r/'etc/nasj/activation-strategy').read_text().strip()=='native'
assert (r/'usr/local/libexec/nasj-bluegreen-activate').stat().st_mode & 0o111
assert (r/'usr/local/sbin/nasj-deploy').stat().st_mode & 0o111
PY
if [[ -z $root ]]; then nginx -t; systemd-analyze verify "$(path /etc/systemd/system/nasj-api@.service)" "$(path /etc/systemd/system/nasj-web@.service)" "$(path /etc/systemd/system/nasj-worker@.service)" "$(path /etc/systemd/system/nasj-bluegreen-recover.service)"; systemctl daemon-reload; fi
python3 "$tx" commit --root "$txroot"
if [[ -z $root ]]; then systemctl enable nasj-bluegreen-recover.service; fi
printf 'package installed; activation strategy remains %s; no services/routes activated\n' "$effective_strategy"
transaction_applied=false
