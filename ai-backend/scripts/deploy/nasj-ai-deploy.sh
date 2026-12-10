#!/usr/bin/env bash
# Root-owned independent deployment helper for the NASJ Python AI worker (AI-P6).
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077

[[ ( $# == 2 || ( $# == 3 && $3 == --attested ) ) && "$1" =~ ^[0-9a-f]{40}$ && "$2" =~ ^sha256:[0-9a-f]{64}$ ]] || exit 2
sha=$1
digest=${2#sha256:}
mode=${3:-manual}

config_dir=${NASJ_AI_CONFIG_DIR:-/etc/nasj-ai}
state_dir=${NASJ_AI_STATE_DIR:-/var/lib/nasj-ai-deploy}
history_dir=$state_dir/history

for trusted_path in "$config_dir" "$state_dir" "$history_dir"; do
  [[ ! -L "$trusted_path" ]] || { echo "Unsafe symlink: $trusted_path" >&2; exit 1; }
done
[[ -f "$config_dir/deploy.conf" && ! -L "$config_dir/deploy.conf" ]]
[[ $(stat -c '%u:%a' "$config_dir/deploy.conf") == 0:600 ]]
[[ -d "$state_dir" && $(stat -c '%u:%g:%a' "$state_dir") == 0:0:700 ]]

exec 9>"$state_dir/deploy.lock"
flock -w 300 9 || { echo 'AI_DEPLOY_LOCK_TIMEOUT' >&2; exit 1; }

pending="$state_dir/pending"
[[ ! -e "$pending" ]] || { echo 'AI_RECOVERY_REQUIRED: inspect the pending AI deployment' >&2; exit 1; }

unset BASH_ENV ENV CDPATH
# shellcheck source=/dev/null
source "$config_dir/deploy.conf"
for required in AI_RELEASE_ROOT AI_CURRENT_LINK AI_RUNTIME_ENV AI_RUNTIME_USER AI_WORKER_UNIT AI_PYTHON_BIN; do
  [[ -n "${!required:-}" ]] || { echo "Missing AI deploy setting: $required" >&2; exit 2; }
done
[[ $(stat -c '%u:%a' "$AI_RELEASE_ROOT") == 0:755 ]]
[[ -L "$AI_CURRENT_LINK" && -d "$AI_RELEASE_ROOT" ]] || { echo 'AI_BOOTSTRAP_REQUIRED' >&2; exit 1; }

old_target=$(readlink -f "$AI_CURRENT_LINK")
[[ "$old_target" == "$AI_RELEASE_ROOT/"* && -d "$old_target" ]]

if [[ $mode == manual ]]; then
  authorization="$config_dir/releases/$sha"
  if [[ ! -f "$authorization" || -L "$authorization" || $(stat -c '%u' "$authorization") != 0 || $((8#$(stat -c '%a' "$authorization") & 022)) != 0 || $(cat "$authorization") != "sha256:$digest" ]]; then
    echo 'AI_RELEASE_AUTHORIZATION_REQUIRED' >&2
    exit 1
  fi
fi

incoming=$(mktemp "$state_dir/incoming.XXXXXX")
assertion_file=$(mktemp "$state_dir/assertion.XXXXXX")
sig_file=$(mktemp "$state_dir/sig.XXXXXX")
staging="$AI_RELEASE_ROOT/.incoming-$sha-$$"
release="$AI_RELEASE_ROOT/$sha"
switched=false

switch_to() {
  local target=$1 temporary
  temporary=$(mktemp -d "$(dirname "$AI_CURRENT_LINK")/.nasj-ai-switch.XXXXXX") || return 1
  ln -s "$target" "$temporary/current" || return 1
  mv -Tf "$temporary/current" "$AI_CURRENT_LINK" || return 1
  rmdir "$temporary"
}

worker_healthy() {
  local py="${AI_CURRENT_LINK}/venv/bin/python"
  [[ -x "$py" ]] || py="${AI_CURRENT_LINK}/.venv/bin/python"
  [[ -x "$py" ]] || py="$AI_PYTHON_BIN"
  systemctl is-active --quiet "$AI_WORKER_UNIT" && \
    runuser -u "$AI_RUNTIME_USER" -- "$py" -c 'from nasj_ai.assistant_v1.worker import QUEUE, main; assert QUEUE == "nasouj.chat.v1" and callable(main)'
}

record_history() {
  local status_label=$1
  mkdir -p "$history_dir"
  chmod 0700 "$history_dir"
  printf '{"sha":"%s","digest":"sha256:%s","old_target":"%s","status":"%s","mode":"%s","ts":"%s"}\n' \
    "$sha" "$digest" "$old_target" "$status_label" "$mode" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    > "$history_dir/$(date -u +%Y%m%dT%H%M%SZ)-$sha.json"
}

finish() {
  local status=$?
  trap - EXIT
  if [[ "$status" != 0 ]]; then
    if [[ "$switched" == true ]]; then
      if switch_to "$old_target" && systemctl restart "$AI_WORKER_UNIT" && worker_healthy; then
        rm -f "$pending"
        record_history "rolled_back"
        echo "AI_ROLLBACK_READY target=$old_target"
      else
        record_history "rollback_failed"
        echo 'AI_ROLLBACK_FAILED: operator intervention required' >&2
      fi
    else
      record_history "failed_before_switch"
    fi
    echo "AI_DEPLOY_FAILED sha=$sha" >&2
  fi
  rm -rf "$staging"
  rm -f "$incoming" "$assertion_file" "$sig_file"
  exit "$status"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

if [[ $mode == --attested ]]; then
  enabled=$config_dir/enable-attested
  pub=$config_dir/release-signing.pub
  claims=$state_dir/provenance-claims
  [[ -f $enabled && ! -L $enabled && $(stat -c '%u:%g:%a' "$enabled") == 0:0:600 ]] || { echo 'AI_ATTESTED_DISABLED' >&2; exit 1; }
  [[ -f $pub && ! -L $pub && $(stat -c '%u:%g' "$pub") == 0:0 && $((8#$(stat -c '%a' "$pub") & 022)) == 0 ]] || { echo 'AI_SIGNING_PUBKEY_UNSAFE' >&2; exit 1; }
  mkdir -p "$claims"
  chmod 0700 "$claims"
  [[ -d $claims && ! -L $claims && $(stat -c '%u:%g:%a' "$claims") == 0:0:700 ]]

  IFS= read -r b64_assertion || { echo 'AI_ASSERTION_MISSING' >&2; exit 1; }
  IFS= read -r b64_sig || { echo 'AI_SIGNATURE_MISSING' >&2; exit 1; }
  python3 - "$b64_assertion" "$b64_sig" "$assertion_file" "$sig_file" <<'PY'
import base64, sys
open(sys.argv[3], "wb").write(base64.b64decode(sys.argv[1].encode(), validate=True))
open(sys.argv[4], "wb").write(base64.b64decode(sys.argv[2].encode(), validate=True))
PY
  openssl pkeyutl -verify -pubin -inkey "$pub" -rawin -in "$assertion_file" -sigfile "$sig_file" >/dev/null 2>&1 || {
    echo 'AI_SIGNATURE_INVALID' >&2
    exit 1
  }
  python3 - "$assertion_file" "$sha" "$digest" <<'PY'
import json, sys
a = json.load(open(sys.argv[1]))
assert a.get("repository") == "wie-challenge/ai-backend", "bad repository"
assert a.get("workflow") == "AI backend checks", "bad workflow"
assert a.get("ref") == "refs/heads/main", "bad ref"
assert a.get("sha") == sys.argv[2], "sha mismatch"
assert a.get("bundle_sha256") == sys.argv[3], "bundle digest mismatch"
assert a.get("protocol") == "nasouj.chat.v1", "protocol mismatch"
for k in ("run_id", "run_attempt", "artifact_id", "artifact_digest"):
    assert str(a.get(k, "")).strip(), f"missing {k}"
PY
fi

timeout 300 head -c 536870913 > "$incoming"
[[ $(stat -c %s "$incoming") -le 536870912 ]]
actual=$(sha256sum "$incoming"); actual=${actual%% *}
if [[ "$actual" != "$digest" ]]; then
  echo 'AI_ARTIFACT_DIGEST_MISMATCH' >&2
  exit 1
fi

if [[ $mode == --attested ]]; then
  if ! mkdir -m 0700 -- "$claims/$sha" 2>/dev/null; then
    if [[ "$old_target" == "$release" && -f "$claims/$sha/digest" && "$(cat "$claims/$sha/digest")" == "sha256:$digest" ]] && worker_healthy; then
      echo "AI_DEPLOY_ALREADY_CURRENT sha=$sha"
      exit 0
    fi
    echo 'AI_PROVENANCE_REPLAY_REJECTED' >&2
    exit 1
  fi
  printf 'sha256:%s\n' "$digest" > "$claims/$sha/digest"
  sync -f "$claims" 2>/dev/null || true
fi

min_free_bytes=${MIN_AI_FREE_BYTES:-4536870912}
avail_bytes=$(df -PB1 "$AI_RELEASE_ROOT" | awk 'NR==2{print $4}')
if [[ -z $avail_bytes || $avail_bytes -lt $min_free_bytes ]]; then
  echo "INSUFFICIENT_AI_DEPLOY_STORAGE avail_bytes=${avail_bytes:-0} required_bytes=$min_free_bytes" >&2
  exit 1
fi

if [[ "$old_target" == "$release" ]] && worker_healthy; then
  echo "AI_DEPLOY_ALREADY_CURRENT sha=$sha"
  exit 0
fi

# Coordinate briefly with website deployments if website deploy.lock is held.
website_lock=${NASJ_WEBSITE_LOCK:-/var/lib/nasj-deploy/deploy.lock}
if [[ -f "$website_lock" && ! -L "$website_lock" ]]; then
  exec 8<"$website_lock"
  flock -w 300 8 || { echo 'AI_WEBSITE_LOCK_CONTENTION_TIMEOUT' >&2; exit 1; }
fi

if [[ ! -e "$release" ]]; then
  mkdir -p "$staging"
  tar -xzf "$incoming" -C "$staging" --no-same-owner --no-same-permissions
  [[ -f "$staging/.release.json" && ! -L "$staging/.release.json" ]] || { echo 'AI_MANIFEST_MISSING' >&2; exit 1; }
  python3 - "$staging/.release.json" "$sha" <<'PY'
import json, sys
m = json.load(open(sys.argv[1]))
if m.get("sha") != sys.argv[2]:
    raise SystemExit("AI_RELEASE_IDENTITY_MISMATCH")
if m.get("protocol") != "nasouj.chat.v1":
    raise SystemExit("AI_INCOMPATIBLE_PROTOCOL")
if m.get("kumo_checkpoint_sha256") != "e7c2c06ac290d5ad42c8528caaefea3e6e0cb3d77227d2eca79f81ee427811a5":
    raise SystemExit("AI_KUMO_CHECKPOINT_MANIFEST_MISMATCH")
PY
  checkpoint="$staging/models/artifacts/wellness/anomaly/kumo/pretrained/upstream_5724bc9d0459/final_model.pth"
  config="$staging/models/artifacts/wellness/anomaly/kumo/pretrained/upstream_5724bc9d0459/curriculum_medium.yaml"
  [[ -f "$checkpoint" && ! -L "$checkpoint" && -f "$config" && ! -L "$config" ]] || {
    echo 'AI_KUMO_MODEL_ASSET_MISSING' >&2
    exit 1
  }
  [[ "$(sha256sum "$checkpoint" | awk '{print $1}')" == 'e7c2c06ac290d5ad42c8528caaefea3e6e0cb3d77227d2eca79f81ee427811a5' ]] || {
    echo 'AI_KUMO_CHECKPOINT_DIGEST_MISMATCH' >&2
    exit 1
  }
  if [[ -x "${AI_SYNC_DEPS_CMD:-}" ]]; then
    "$AI_SYNC_DEPS_CMD" "$staging"
  else
    "$AI_PYTHON_BIN" -m venv "$staging/venv"
    whl=$(find "$staging" -maxdepth 2 -name 'nasj_ai-*.whl' | head -n 1)
    [[ -n "$whl" ]] || { echo 'AI_WHEEL_MISSING' >&2; exit 1; }
    "$staging/venv/bin/pip" install --quiet --upgrade pip
    "$staging/venv/bin/pip" install --quiet "$whl"
  fi
  chown -R root:root "$staging"
  chmod -R a+rX,go-w "$staging"
  printf '%s\n' "$digest" > "$staging/.artifact-sha256"
  chmod 444 "$staging/.artifact-sha256"
  mv "$staging" "$release"
else
  [[ -f "$release/.artifact-sha256" && "$(cat "$release/.artifact-sha256")" == "$digest" ]] || {
    echo 'AI_EXISTING_RELEASE_DIGEST_MISMATCH' >&2
    exit 1
  }
fi

python3 - "$release/.release.json" <<'PY'
import json, sys
m = json.load(open(sys.argv[1]))
if m.get("protocol") != "nasouj.chat.v1":
    raise SystemExit("AI_INCOMPATIBLE_PROTOCOL")
if m.get("kumo_checkpoint_sha256") != "e7c2c06ac290d5ad42c8528caaefea3e6e0cb3d77227d2eca79f81ee427811a5":
    raise SystemExit("AI_KUMO_CHECKPOINT_MANIFEST_MISMATCH")
PY

printf '%s %s %s\n' "$sha" "$digest" "$old_target" > "$pending"
switch_to "$release"
switched=true
systemctl restart "$AI_WORKER_UNIT"
worker_healthy
rm -f "$pending"
printf '%s %s\n' "$sha" "$digest" > "$state_dir/current"
printf '%s\n' "$old_target" > "$state_dir/previous"
record_history "ready"

# Release retention: keep latest 5 releases, never removing current or previous.
python3 - "$AI_RELEASE_ROOT" "$release" "$old_target" <<'PY'
import shutil, sys
from pathlib import Path
root, cur, prev = Path(sys.argv[1]), Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
dirs = sorted(
    [p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".") and p.resolve() not in (cur, prev)],
    key=lambda p: p.stat().st_mtime,
    reverse=True,
)
for old in dirs[3:]:
    shutil.rmtree(old, ignore_errors=True)
PY

echo "AI_DEPLOY_READY sha=$sha sha256=$digest"
