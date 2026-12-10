#!/usr/bin/env bash
# Administrator-installed helper for the existing FelCloud systemd services.
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
deploy_stage=bootstrap
early_diagnostic() {
  local status=$?
  if (( status != 0 )); then
    printf 'DEPLOY_STAGE_FAILED stage=%s status=%s\n' "$deploy_stage" "$status" >&2
  fi
}
trap early_diagnostic EXIT
deploy_stage=input_validation
[[ ( $# == 2 || ( $# == 3 && $3 == --attested ) ) && "$1" =~ ^[0-9a-f]{40}$ && "$2" =~ ^sha256:[0-9a-f]{64}$ ]] || exit 2
sha=$1 digest=${2#sha256:} mode=${3:-manual}
config_dir=/etc/nasj
state_dir=/var/lib/nasj-deploy
log_dir=$state_dir/logs
extractor=/usr/local/libexec/nasj-extract-release.py
deploy_stage=trusted_path_preflight
for trusted_path in "$config_dir" "$state_dir" "$log_dir" /usr/local/sbin/nasj-deploy "$extractor"; do
  [[ ! -L "$trusted_path" ]] || { echo "Unsafe symlink: $trusted_path" >&2; exit 1; }
done
[[ $(stat -c '%u' "$config_dir") == 0 && $(stat -c '%a' "$config_dir") == 711 ]]
[[ -f "$config_dir/deploy.conf" && ! -L "$config_dir/deploy.conf" ]]
[[ $(stat -c '%u' "$config_dir/deploy.conf") == 0 && $(stat -c '%a' "$config_dir/deploy.conf") == 600 ]]
for trusted_path in / /etc /var /var/lib /usr /usr/local /usr/local/libexec /usr/local/sbin; do
  [[ $(stat -c '%u' "$trusted_path") == 0 && ! -L "$trusted_path" && $((8#$(stat -c '%a' "$trusted_path") & 022)) == 0 ]] || { echo "Unsafe trusted path parent: $trusted_path" >&2; exit 1; }
done
# Validate every ancestor of the log directory, including ancestors that are
# not on the other trusted paths.
trusted_path=$log_dir
while [[ $trusted_path != / ]]; do
  trusted_path=$(dirname -- "$trusted_path")
  [[ -d "$trusted_path" && $(stat -c '%u' "$trusted_path") == 0 && ! -L "$trusted_path" && $((8#$(stat -c '%a' "$trusted_path") & 022)) == 0 ]] || {
    echo "Unsafe trusted path parent: $trusted_path" >&2
    exit 1
  }
done
for trusted_path in "$state_dir" "$log_dir"; do
  [[ -d "$trusted_path" && $(stat -c '%u:%g:%a' "$trusted_path") == 0:0:700 ]] || {
    echo "Unsafe deployment directory: $trusted_path" >&2
    exit 1
  }
done
deploy_stage=deployment_lock
exec 9>"$state_dir/deploy.lock"
flock -w 900 9 || { echo 'DEPLOY_LOCK_TIMEOUT'; exit 1; }
pending="$state_dir/pending"
deploy_stage=pending_transaction_preflight
[[ ! -e "$pending" ]] || { echo 'RECOVERY_REQUIRED: inspect the pending deployment'; exit 1; }
unset BASH_ENV ENV CDPATH
deploy_stage=deployment_configuration
# shellcheck source=/dev/null
source "$config_dir/deploy.conf"
for required in RELEASE_ROOT CURRENT_LINK RUNTIME_ENV MIGRATION_ENV RUNTIME_USER MIGRATION_USER NODE_BIN PUBLIC_HEALTH_URL; do
  [[ -n "${!required:-}" ]] || { echo "Missing deploy setting: $required" >&2; exit 2; }
done
[[ $(stat -c '%u:%a' "$RELEASE_ROOT") == 0:755 ]]
[[ "$PUBLIC_HEALTH_URL" =~ ^https://[a-zA-Z0-9.-]+/api/health/ready$ ]] || exit 2
[[ "$RELEASE_ROOT" == /* && "$CURRENT_LINK" == /* ]]
deploy_stage=active_release_preflight
# Initial adoption is a separate reviewed cutover. Never replace an existing real live directory.
if [[ ! -L "$CURRENT_LINK" || ! -d "$RELEASE_ROOT" ]]; then
  echo 'NATIVE_BOOTSTRAP_REQUIRED: preserve the existing live directory before enabling CD' >&2
  exit 1
fi
[[ $(stat -c '%u:%a' "$(dirname "$CURRENT_LINK")") == 0:755 && ! -L "$RELEASE_ROOT" ]]
[[ $(stat -c '%d' "$(dirname "$CURRENT_LINK")") == $(stat -c '%d' "$RELEASE_ROOT") ]]
old_target=$(readlink -f "$CURRENT_LINK")
[[ "$old_target" == "$RELEASE_ROOT/"* && -d "$old_target" ]]
old_sha=${LEGACY_SHA:-bootstrap}
if [[ -f "$old_target/.release.json" ]]; then
  old_sha=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha"])' "$old_target/.release.json")
fi
# Keep historical evidence. Refuse new attempts before the budget fills; an
# operator can archive old logs outside this tree under the deployment lock.
deploy_stage=log_budget_preflight
read -r log_bytes _ < <(du -sb -- "$log_dir")
if [[ $log_bytes -ge 61865984 || $(find "$log_dir" -mindepth 1 -printf . | wc -c) -ge 1019 ]]; then
  echo 'DEPLOY_LOG_BUDGET_EXHAUSTED: archive reviewed logs before retrying' >&2
  exit 1
fi
log=$(mktemp "$log_dir/$(date -u +%Y%m%dT%H%M%S)-$sha.XXXXXXXX.log")
# Bound captured output without cutting off the authenticated SSH response.
exec > >(tee -p >(head -c 1048576 >"$log")) 2>&1
incoming=$(mktemp "$state_dir/incoming.XXXXXX")
staging="$RELEASE_ROOT/.incoming-$sha-$$"
release="$RELEASE_ROOT/$sha"
switched=false
failure_line=
failure_status=
deploy_stage=release_preflight
record_deploy_error() {
  failure_status=$1
  failure_line=$2
}
trap 'record_deploy_error "$?" "$LINENO"' ERR
switch_to() {
  local target=$1 temporary
  [[ $(stat -c '%d' "$(dirname "$CURRENT_LINK")") == $(stat -c '%d' "$RELEASE_ROOT") ]] || return 1
  temporary=$(mktemp -d "$(dirname "$CURRENT_LINK")/.nasj-switch.XXXXXX") || return 1
  ln -s "$target" "$temporary/current" || return 1
  mv -Tf "$temporary/current" "$CURRENT_LINK" || return 1
  rmdir "$temporary"
}

probe() {
  local body
  body=$(curl --fail --silent --show-error --connect-timeout 3 --max-time 5 "$1") || return 1
  [[ "$body" =~ \"status\"[[:space:]]*:[[:space:]]*\"ready\" ]]
}
bluegreen_slot() {
  local active_route=/etc/nasj/blue-green/routes.active.conf target
  [[ -L $active_route ]] || return 1
  target=$(readlink -f -- "$active_route") || return 1
  case "$target" in
    /etc/nasj/blue-green/routes/routes.blue.conf) printf 'blue\n' ;;
    /etc/nasj/blue-green/routes/routes.green.conf) printf 'green\n' ;;
    *) return 1 ;;
  esac
}
bluegreen_ready() {
  local slot api_port web_port
  slot=$(bluegreen_slot) || return 1
  case "$slot" in
    blue) api_port=3101; web_port=3100 ;;
    green) api_port=3103; web_port=3102 ;;
    *) return 1 ;;
  esac
  systemctl is-active --quiet "nasj-api@$slot.service" && \
    systemctl is-active --quiet "nasj-web@$slot.service" && \
    probe "http://127.0.0.1:$api_port/api/health/ready" && \
    curl --fail --silent --show-error --connect-timeout 3 --max-time 5 \
      --output /dev/null "http://127.0.0.1:$web_port/" && \
    probe "$PUBLIC_HEALTH_URL"
}
ready() {
  local _attempt
  if [[ ${activation_strategy:-native} == blue-green ]]; then
    bluegreen_ready
    return $?
  fi
  for _attempt in {1..60}; do
    if probe http://127.0.0.1:3001/api/health/ready && \
       curl --fail --silent --show-error --max-time 5 --output /dev/null http://127.0.0.1:3000/; then
      probe "$PUBLIC_HEALTH_URL"
      return $?
    fi
    sleep 2
  done
  return 1
}
worker_ready() (
  ulimit -f 1024
  if [[ ${activation_strategy:-native} == blue-green ]]; then
    local slot blue_active=false green_active=false legacy_active=false
    slot=$(bluegreen_slot) || return 1
    systemctl is-active --quiet nasj-worker@blue.service && blue_active=true
    systemctl is-active --quiet nasj-worker@green.service && green_active=true
    systemctl is-active --quiet nasj-worker.service && legacy_active=true
    [[ $legacy_active == false && $blue_active != "$green_active" ]] || return 1
    [[ ( $slot == blue && $blue_active == true ) || ( $slot == green && $green_active == true ) ]] || return 1
  else
    systemctl is-active --quiet nasj-worker.service || return 1
  fi
  runuser -u "$RUNTIME_USER" -- "$NODE_BIN" --env-file="$RUNTIME_ENV" \
    "$CURRENT_LINK/apps/api/dist/jobs/main.js" --status >"$log.worker" 2>&1
)

# Activation is deliberately downstream of D5 authorization, artifact digest,
# provenance/replay, schema, migration and backup gates. Adapters receive the
# already-locked D5 transaction context; they must not acquire another lock or
# create another authoritative pending/current record.
activation_strategy=${ACTIVATION_STRATEGY:-native}
activate_release() {
  case "$activation_strategy" in
    native)
      systemctl stop nasj-worker.service
      switch_to "$release"
      systemctl restart nasj-api.service nasj-web.service
      ready
      systemctl start nasj-worker.service
      worker_ready
      ;;
    blue-green)
      local adapter=/usr/local/libexec/nasj-bluegreen-activate
      [[ -f $adapter && ! -L $adapter && $(stat -c '%u:%g:%a' "$adapter") == 0:0:755 ]] || {
        echo 'BLUE_GREEN_ADAPTER_UNAVAILABLE' >&2
        return 1
      }
      # fd 9 is D5's exclusive deployment lock. D5's pending record already
      # exists and is durable before this call. The adapter may only update
      # slot/routing state; D5 finalizes current/previous after it succeeds.
      NASJ_D5_LOCK_FD=9 NASJ_D5_PENDING="$pending" \
        "$adapter" activate "$old_target" "$release" "$sha" "$digest" 9
      ;;
    *)
      echo "INVALID_ACTIVATION_STRATEGY: $activation_strategy" >&2
      return 2
      ;;
  esac
}
finish() {
  local status=$?
  trap - EXIT
  if [[ "$status" != 0 ]]; then
    echo "DEPLOY_FAILED sha=$sha"
    printf 'DEPLOY_STAGE_FAILED stage=%s status=%s\n' "${deploy_stage:-unknown}" "$status"
    if [[ -n "$failure_line" && -n "$failure_status" ]]; then
      printf 'DEPLOY_STEP_FAILED line=%s status=%s\n' "$failure_line" "$failure_status"
    fi
    if [[ "$activation_strategy" == blue-green ]]; then
      # The blue-green adapter owns Nginx routing and slot services. A native
      # stop-start rollback here could disagree with the actual Nginx route.
      # Preserve a transaction only when D5 created one. Authorization,
      # provenance and replay failures happen before that durable boundary.
      if [[ -e "$pending" ]]; then
        echo 'BLUE_GREEN_RECOVERY_REQUIRED: D5 pending transaction retained'
      else
        echo 'BLUE_GREEN_RECOVERY_NOT_NEEDED: no D5 pending transaction'
      fi
    elif [[ "$switched" == true ]]; then
      if systemctl stop nasj-worker.service && switch_to "$old_target" && \
         systemctl restart nasj-api.service nasj-web.service && ready && \
         systemctl start nasj-worker.service && worker_ready; then
        rm -f "$pending"
        echo "ROLLBACK_READY sha=$old_sha"
      else
        echo 'ROLLBACK_FAILED: operator intervention required'
      fi
    fi
  fi
  rm -f "$incoming"
  # Failed/staged releases are retained for administrator diagnosis; no data or volumes are pruned.
  exit "$status"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
# The transport credential alone cannot approve code for execution on this host.
authorization="$config_dir/releases/$sha"
deploy_stage=release_authorization
if [[ $mode == manual ]]; then
  if [[ ! -f "$authorization" || -L "$authorization" || $(stat -c '%u' "$authorization") != 0 ]]; then
    echo 'RELEASE_AUTHORIZATION_REQUIRED'
    exit 1
  fi
  authorization_permissions=$(stat -c '%a' "$authorization")
  # Octal digits 2, 3, 6 and 7 carry write permission.
  if [[ $authorization_permissions =~ [2367][0-7]$ || $authorization_permissions =~ [2367]$ ||
        $(cat "$authorization") != "sha256:$digest" ]]; then
    echo 'RELEASE_AUTHORIZATION_REQUIRED'
    exit 1
  fi
fi
# Limit the authenticated upload before considering any live-service changes (1 GiB compressed).
deploy_stage=artifact_upload
timeout 600 head -c 1073741825 > "$incoming"
[[ $(stat -c %s "$incoming") -le 1073741824 ]]
actual=$(sha256sum "$incoming"); actual=${actual%% *}
[[ "$actual" == "$digest" ]]
if [[ $mode == --attested ]]; then
  deploy_stage=attestation_verification
  enabled=$config_dir/enable-attested
  [[ -f $enabled && ! -L $enabled && $(stat -c '%u:%g:%a' "$enabled") == 0:0:600 ]]
  verifier=/usr/local/libexec/nasj-verify-release-provenance
  claims=$state_dir/provenance-claims
  [[ -f $verifier && ! -L $verifier && $(stat -c '%u:%g:%a' "$verifier") == 0:0:755 ]]
  [[ -d $claims && ! -L $claims && $(stat -c '%u:%g:%a' "$claims") == 0:0:700 ]]
  "$verifier" "$incoming" "$sha" "$digest"
  provenance_claim_consumed=false
  # A previously consumed source is a no-op only if that exact release is
  # active, recorded as current, and both application and worker checks pass.
  if [[ -e $claims/$sha ]]; then
    # Identical delivery is a no-op only while that exact release is healthy
    # and active, never after interruption or a rollback to an older release.
    if [[ $old_target == "$release" && -f $claims/$sha/digest &&
          $(cat "$claims/$sha/digest") == "sha256:$digest" &&
          -f $state_dir/current && $(cat "$state_dir/current") == "$sha $digest" ]] &&
       ready && worker_ready; then
      echo "DEPLOY_ALREADY_CURRENT sha=$sha"
      exit 0
    fi
    echo 'PROVENANCE_REPLAY_REJECTED' >&2
    exit 1
  fi
fi
consume_provenance_claim() {
  [[ $mode == --attested ]] || return 0
  [[ ${provenance_claim_consumed:-false} == false ]] || return 0
  # D5 state is the recovery authority and must be durable before a source is
  # consumed. Build the complete claim privately, then atomically publish it.
  local staged_claim
  staged_claim=$(mktemp -d "$claims/.claim-$sha.XXXXXXXX") || return 1
  chmod 0700 "$staged_claim"
  printf 'sha256:%s\n' "$digest" > "$staged_claim/digest"
  chmod 0600 "$staged_claim/digest"
  sync -f "$staged_claim/digest"
  if ! mv -T -- "$staged_claim" "$claims/$sha" 2>/dev/null; then
    rmdir "$staged_claim" 2>/dev/null || true
    echo 'PROVENANCE_REPLAY_REJECTED' >&2
    return 1
  fi
  sync -f "$claims"
  provenance_claim_consumed=true
}
if [[ -e "$release" ]]; then
  [[ -f "$release/.artifact-sha256" && "$(cat "$release/.artifact-sha256")" == "$digest" ]]
  min_free_bytes=${MIN_DEPLOY_FREE_BYTES:-4536870912}
  min_free_inodes=${MIN_DEPLOY_FREE_INODES:-10000}
else
  [[ ! -e "$release" && ! -L "$release" ]]
  # Enforce RabbitMQ 4.0 GB disk guard + 512 MiB recovery reserve + 1.5 GiB extraction budget.
  min_free_bytes=$(( ${MIN_DEPLOY_FREE_BYTES:-4536870912} + ${RELEASE_EXTRACT_RESERVE_BYTES:-1610612736} ))
  min_free_inodes=${MIN_DEPLOY_INODES_EXTRACT:-60000}
fi
avail_bytes=$(df -PB1 "$RELEASE_ROOT" | awk 'NR==2{print $4}')
avail_inodes=$(df -Pi "$RELEASE_ROOT" | awk 'NR==2{print $4}')
if [[ -z $avail_bytes || $avail_bytes -lt $min_free_bytes ]]; then
  echo "INSUFFICIENT_DEPLOY_STORAGE avail_bytes=${avail_bytes:-0} required_bytes=$min_free_bytes" >&2
  exit 1
fi
if [[ -z $avail_inodes || $avail_inodes -lt $min_free_inodes ]]; then
  echo "INSUFFICIENT_DEPLOY_INODES avail_inodes=${avail_inodes:-0} required_inodes=$min_free_inodes" >&2
  exit 1
fi
if [[ ! -e "$release" ]]; then
  deploy_stage=release_extraction
  python3 "$extractor" "$incoming" "$staging" "$sha"
  chown -R root:root "$staging"
  expected_node=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["node"])' "$staging/.release.json")
  [[ $("$NODE_BIN" --version) == "$expected_node" ]]
  printf '%s\n' "$digest" > "$staging/.artifact-sha256"
  chmod 444 "$staging/.artifact-sha256"
  [[ ! -e "$staging/.env" && ! -L "$staging/.env" ]]
  ln -s "$RUNTIME_ENV" "$staging/.env"
  install -d -o "$RUNTIME_USER" -g "$RUNTIME_USER" -m 700 "$staging/apps/web/.next/cache"
  mv "$staging" "$release"
fi
# A reused immutable release still needs runtime compatibility verification.
expected_node=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["node"])' "$release/.release.json")
[[ $("$NODE_BIN" --version) == "$expected_node" ]]
echo "RELEASE_VERIFIED sha=$sha sha256=$digest"
if [[ $activation_strategy == blue-green ]]; then
  python3 -c '
import json
import re
import sys
from pathlib import Path

old, candidate = (json.loads(Path(path).read_text()) for path in sys.argv[1:])
protocol = old.get("worker_protocol")
valid = isinstance(protocol, str) and len(protocol) <= 64 and re.fullmatch(r"(?:[a-z][a-z0-9.-]*-)?v[1-9][0-9]*", protocol)
raise SystemExit(not valid or protocol != candidate.get("worker_protocol"))
' "$old_target/.release.json" "$release/.release.json" || {
    echo 'WORKER_PROTOCOL_UNPROVEN: refusing blue-green deployment before migration' >&2
    exit 1
  }
fi
schema() (
  ulimit -f 1024
  runuser -u "$RUNTIME_USER" -- "$NODE_BIN" --env-file="$RUNTIME_ENV" \
    "$release/apps/api/scripts/deploy-check-schema.mjs"
)
deploy_stage=schema_preflight
schema_status=0
schema >"$log.schema" 2>&1 || schema_status=$?
migration_state=unchanged
backup_verified=false
migration_approval=none
case "$schema_status" in
  0) ;;
  10)
    deploy_stage=migration_authorization
    approval_file=$config_dir/approvals/$sha
    expected_approval="expand-contract $old_sha sha256:$digest"
    if [[ ! -e $approval_file ]]; then
      echo "MIGRATION_AUTHORIZATION_REQUIRED sha=$sha" >&2
      exit 1
    fi
    if [[ ! -f $approval_file || -L $approval_file ||
          $(stat -c '%u:%g:%a' "$approval_file") != 0:0:600 ||
          $(cat "$approval_file") != "$expected_approval" ]]; then
      echo "MIGRATION_AUTHORIZATION_INVALID sha=$sha" >&2
      exit 1
    fi
    deploy_stage=backup_verification
    backup_helper=$config_dir/backup-before-migrate
    if [[ ! -f $backup_helper || -L $backup_helper || ! -x $backup_helper ||
          $(stat -c '%u:%g:%a' "$backup_helper") != 0:0:755 ]]; then
      echo 'MIGRATION_BACKUP_UNAVAILABLE' >&2
      exit 1
    fi
    # Drain excess diagnostics without limiting the backup program's archive writes.
    backup_status=0
    "$backup_helper" "$sha" > >(head -c 1048576 >"$log.backup"; cat >/dev/null) 2>&1 || backup_status=$?
    if (( backup_status != 0 )); then
      echo "MIGRATION_BACKUP_FAILED status=$backup_status" >&2
      exit 1
    fi
    migration_state=approved_expand_contract
    backup_verified=true
    migration_approval=$expected_approval
    if [[ $mode == --attested ]]; then
      deploy_stage=main_head_revalidation
      "$verifier" --main-head "$sha"
    fi
    migration_transaction() {
      local phase=$1
      printf '%s\n%s\nstrategy=%s\nsha=%s\ndigest=sha256:%s\nphase=%s\nmigration=%s\nbackup_verified=%s\nmigration_approval=%s\n' \
        "$old_target" "$release" "$activation_strategy" "$sha" "$digest" "$phase" \
        "$migration_state" "$backup_verified" "$migration_approval" > "$pending.tmp"
      sync -f "$pending.tmp"
      mv -T "$pending.tmp" "$pending"
      sync -f "$state_dir"
    }
    # Persist migration under D5's existing authoritative transaction before
    # Prisma can make any database change. Recovery retains ambiguous phases.
    deploy_stage=d5_migration_transaction
    migration_transaction migration_running
    if [[ $mode == --attested ]]; then
      deploy_stage=provenance_claim
      consume_provenance_claim
    fi
    deploy_stage=database_migration
    migration_status=0
    (
      ulimit -f 1024
      cd "$release/apps/api"
      runuser -u "$MIGRATION_USER" -- "$NODE_BIN" --env-file="$MIGRATION_ENV" \
        node_modules/prisma/build/index.js migrate deploy
    ) >"$log.migration" 2>&1 || migration_status=$?
    if (( migration_status != 0 )); then
      echo "MIGRATION_FAILED status=$migration_status; D5 transaction retained" >&2
      exit 1
    fi
    deploy_stage=migration_postcheck
    schema_status=0
    schema >"$log.schema" 2>&1 || schema_status=$?
    if (( schema_status != 0 )); then
      echo "MIGRATION_POSTCHECK_FAILED status=$schema_status; D5 transaction retained" >&2
      exit 1
    fi
    deploy_stage=d5_migration_complete
    migration_transaction migration_complete
    ;;
  11)
    echo 'INCOMPATIBLE_ROLLBACK_REJECTED: target release is incompatible with current database schema' >&2
    exit 1
    ;;
  *) echo 'SCHEMA_CHECK_FAILED: running application unchanged'; false ;;
esac
if [[ "$old_target" == "$release" ]]; then
  deploy_stage=healthy_same_sha_check
  ready && worker_ready
  echo "DEPLOY_ALREADY_CURRENT sha=$sha"
  exit 0
fi
if [[ $mode == --attested ]]; then
  deploy_stage=main_head_revalidation
  "$verifier" --main-head "$sha"
fi
deploy_stage=d5_activation_transaction
printf '%s\n%s\nstrategy=%s\nsha=%s\ndigest=sha256:%s\nphase=activating\nmigration=%s\nbackup_verified=%s\nmigration_approval=%s\n' \
  "$old_target" "$release" "$activation_strategy" "$sha" "$digest" "$migration_state" "$backup_verified" "$migration_approval" > "$pending.tmp"
sync -f "$pending.tmp"
mv -T "$pending.tmp" "$pending"
sync -f "$state_dir"
if [[ $mode == --attested ]]; then
  deploy_stage=provenance_claim
  consume_provenance_claim
fi
switched=true
deploy_stage=application_activation
activate_release
# Blue-green activation owns traffic and slot services, while this existing D5
# helper owns the canonical release symlink and durable current/previous files.
# Update the symlink only after adapter success; startup recovery reconciles a
# crash between this atomic switch and D5's pointer writes.
if [[ "$activation_strategy" == blue-green ]]; then
  switch_to "$release"
fi
printf '%s\n' "$old_target" > "$state_dir/previous.tmp"
mv "$state_dir/previous.tmp" "$state_dir/previous"
printf '%s %s\n' "$sha" "$digest" > "$state_dir/current.tmp"
mv "$state_dir/current.tmp" "$state_dir/current"
rm -f "$pending"
echo "DEPLOY_READY sha=$sha sha256=$digest"
