#!/usr/bin/env bash
# Root helper behind separate, forced-command migration operator SSH keys.
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077

fail() { printf 'MIGRATION_OPERATOR_REJECTED reason=%s\n' "$1" >&2; exit 1; }
[[ $EUID == 0 && $# -ge 1 ]] || fail invalid_arguments
operation=$1
if [[ $operation == inspect && $# == 6 ]]; then
  sha=$2 digest=$3 run=$4 attempt=$5 artifact=$6
  old_sha='' expected_csv='' actor='' approval_run=''
elif [[ $operation == authorize && $# == 10 ]]; then
  sha=$2 digest=$3 run=$4 attempt=$5 artifact=$6
  old_sha=$7 expected_csv=$8 actor=$9 approval_run=${10}
  [[ $old_sha =~ ^[0-9a-f]{40}$ && $actor =~ ^[A-Za-z0-9-]{1,39}$ &&
     $approval_run =~ ^[1-9][0-9]*$ ]] || fail invalid_arguments
else
  fail invalid_arguments
fi
[[ $sha =~ ^[0-9a-f]{40}$ && $digest =~ ^[a-f0-9]{64}$ &&
   $run =~ ^[1-9][0-9]*$ && $attempt =~ ^[1-9][0-9]*$ &&
   $artifact =~ ^[1-9][0-9]*$ ]] || fail invalid_arguments

config_dir=/etc/nasj
state_dir=/var/lib/nasj-deploy
verifier=/usr/local/libexec/nasj-verify-release-provenance
extractor=/usr/local/libexec/nasj-extract-release.py
[[ -d $config_dir && ! -L $config_dir && $(stat -c '%u:%a' "$config_dir") == 0:711 ]] || fail unsafe_config
[[ -f $config_dir/deploy.conf && ! -L $config_dir/deploy.conf &&
   $(stat -c '%u:%a' "$config_dir/deploy.conf") == 0:600 ]] || fail unsafe_config
[[ -d $state_dir/staged && ! -L $state_dir/staged &&
   $(stat -c '%u:%g:%a' "$state_dir/staged") == 0:0:700 ]] || fail unsafe_state
[[ -x $verifier && ! -L $verifier && -x $extractor && ! -L $extractor ]] || fail verifier_unavailable
exec 9>"$state_dir/deploy.lock"
if [[ $operation == inspect ]]; then
  flock -s -w 60 9 || fail deploy_lock_timeout
else
  flock -w 900 9 || fail deploy_lock_timeout
fi
[[ ! -e $state_dir/pending ]] || fail recovery_required

tmp=$(mktemp -d "$state_dir/staged/migration-operator.XXXXXXXX")
chmod 0700 "$tmp"
audit_temp=''
approval_temp=''
inspect_dir=''
cleanup() {
  # The extracted release is large and lives under RELEASE_ROOT (see below); always remove it.
  [[ -z $inspect_dir || $inspect_dir != "${RELEASE_ROOT:-/nonexistent}"/.migration-inspect.* ]] || rm -rf -- "$inspect_dir"
  rm -f -- "$tmp/bundle.tar.gz" "$tmp/schema.log" "$tmp/backup.log" "${approval_temp:-}" "${audit_temp:-}"
  rmdir -- "$tmp" 2>/dev/null || true
}
trap cleanup EXIT
head -c 1073741825 >"$tmp/bundle.tar.gz"
bundle_size=$(stat -c %s "$tmp/bundle.tar.gz")
(( bundle_size > 0 && bundle_size <= 1073741824 )) || fail invalid_bundle_size
verified=$("$verifier" "$tmp/bundle.tar.gz" "$sha" "$digest") || fail artifact_verification_failed
grep -Fq "for $sha (run $run, attempt $attempt, artifact $artifact)" <<<"$verified" || fail artifact_binding_mismatch

# deploy.conf is root-owned mode 0600 and is also used by nasj-deploy.
# shellcheck source=/dev/null
source "$config_dir/deploy.conf"
for key in RELEASE_ROOT CURRENT_LINK RUNTIME_ENV RUNTIME_USER NODE_BIN; do
  declare -p "$key" >/dev/null 2>&1 || fail deploy_configuration
done
[[ $RELEASE_ROOT == /* && $CURRENT_LINK == /* && -L $CURRENT_LINK ]] || fail active_release_unavailable
active_target=$(readlink -f -- "$CURRENT_LINK") || fail active_release_unavailable
[[ $active_target == "$RELEASE_ROOT/"* && -f $active_target/.release.json ]] || fail active_release_unavailable
active_sha=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha"])' "$active_target/.release.json") || fail active_release_unavailable
[[ $active_sha =~ ^[0-9a-f]{40}$ ]] || fail active_release_unavailable

# The runtime user runs the schema check, so the extracted release must be reachable by it. The
# protected state directory is root-only; RELEASE_ROOT is the world-traversable home of every
# release (deploy.sh stages there too) and the extractor makes the tree itself world-readable.
[[ -d $RELEASE_ROOT && ! -L $RELEASE_ROOT && $(stat -c '%u:%a' "$RELEASE_ROOT") == 0:755 ]] || fail deploy_configuration
inspect_dir=$(mktemp -d "$RELEASE_ROOT/.migration-inspect.XXXXXXXX") || fail extraction_staging_failed
chmod 0755 "$inspect_dir"
python3 "$extractor" "$tmp/bundle.tar.gz" "$inspect_dir/release" "$sha" >/dev/null || fail invalid_bundle

schema_status=0
runuser -u "$RUNTIME_USER" -- "$NODE_BIN" --env-file="$RUNTIME_ENV" \
  "$inspect_dir/release/apps/api/scripts/deploy-check-schema.mjs" >"$tmp/schema.log" 2>&1 || schema_status=$?
mapfile -t pending_migrations < <(sed -n 's/^SCHEMA_PENDING name=//p' "$tmp/schema.log" | sort)
for migration in "${pending_migrations[@]}"; do
  [[ $migration =~ ^[A-Za-z0-9_-]{1,120}$ ]] || fail schema_preflight_invalid
done
pending_json=$(printf '%s\n' "${pending_migrations[@]}" | jq -Rsc 'split("\n") | map(select(length > 0))')
if (( schema_status == 0 )); then
  [[ ${#pending_migrations[@]} == 0 ]] || fail schema_preflight_invalid
elif (( schema_status == 10 )); then
  [[ ${#pending_migrations[@]} -gt 0 ]] || fail schema_preflight_invalid
else
  fail schema_preflight_failed
fi

backup_hook=$config_dir/backup-before-migrate
backup_ready=false
if [[ -f $backup_hook && ! -L $backup_hook &&
      $(stat -c '%u:%g:%a' "$backup_hook") == 0:0:755 && -x $backup_hook ]]; then
  backup_ready=true
fi
if [[ $operation == inspect ]]; then
  jq -cn --arg candidate_sha "$sha" --arg bundle_sha256 "$digest" \
    --argjson run_id "$run" --argjson run_attempt "$attempt" --argjson artifact_id "$artifact" \
    --arg active_release_sha "$active_sha" --argjson pending_migrations "$pending_json" \
    --argjson backup_hook_ready "$backup_ready" \
    '{candidate_sha:$candidate_sha,bundle_sha256:$bundle_sha256,run_id:$run_id,
      run_attempt:$run_attempt,artifact_id:$artifact_id,active_release_sha:$active_release_sha,
      pending_migrations:$pending_migrations,requires_migration:($pending_migrations|length>0),
      backup_hook_ready:$backup_hook_ready,d5_pending:false}'
  exit 0
fi

[[ $backup_ready == true ]] || fail backup_hook_unavailable
[[ $active_sha == "$old_sha" ]] || fail active_release_changed
(( ${#pending_migrations[@]} > 0 )) || fail no_pending_migrations
[[ $expected_csv =~ ^[A-Za-z0-9_-]{1,120}(,[A-Za-z0-9_-]{1,120})*$ ]] || fail invalid_expected_migrations
actual_csv=$(IFS=,; printf '%s' "${pending_migrations[*]}")
[[ $actual_csv == "$expected_csv" ]] || fail pending_migrations_changed
approval_dir=$config_dir/approvals
[[ -d $approval_dir && ! -L $approval_dir && $(stat -c '%u:%g:%a' "$approval_dir") == 0:0:700 ]] || fail unsafe_approval_directory
approval_file=$approval_dir/$sha
[[ ! -e $approval_file && ! -L $approval_file ]] || fail approval_already_exists

# The hook must create a fresh off-host Neon point and verify the encrypted
# local archive before returning NASJ_BACKUP_READY. Output is bounded.
backup_status=0
timeout 600 "$backup_hook" "$sha" >"$tmp/backup.log" 2>&1 || backup_status=$?
(( backup_status == 0 )) || fail backup_verification_failed
(( $(stat -c %s "$tmp/backup.log") <= 1048576 )) || fail backup_receipt_oversized
grep -Eq '^NASJ_BACKUP_READY id=[A-Za-z0-9._:-]+ release=' "$tmp/backup.log" || fail backup_receipt_missing
backup_receipt=$(sed -n 's/^NASJ_BACKUP_READY id=\([^ ]*\).*/\1/p' "$tmp/backup.log" | tail -n 1)
[[ $backup_receipt =~ ^[A-Za-z0-9._:-]{1,128}$ ]] || fail backup_receipt_invalid
for receipt_file in /var/lib/nasj-backup/latest /var/lib/nasj-backup/latest-offsite; do
  [[ -f $receipt_file && ! -L $receipt_file &&
     $(stat -c '%u:%g:%a' "$receipt_file") == 0:0:600 ]] || fail backup_receipt_unavailable
done
jq -e --arg id "$backup_receipt" --arg release "$sha" \
  '.id==$id and .release==$release and (.sha256|test("^[a-f0-9]{64}$")) and
   (.evidence|test("^NASJ_EVIDENCE:[0-9]+:[0-9]+:[a-f0-9]{32}:[a-f0-9]{32}$"))' \
  /var/lib/nasj-backup/latest >/dev/null || fail local_backup_receipt_mismatch
jq -e --arg id "$backup_receipt" --arg release "$sha" \
  '.id==$id and .release==$release and (.neon_database|type=="string" and length>0) and
   (.sha256|test("^[a-f0-9]{64}$")) and
   (.evidence|test("^NASJ_EVIDENCE:[0-9]+:[0-9]+:[a-f0-9]{32}:[a-f0-9]{32}$"))' \
  /var/lib/nasj-backup/latest-offsite >/dev/null || fail offsite_backup_receipt_mismatch
backup_log_sha=$(sha256sum "$tmp/backup.log" | awk '{print $1}')

approval_text="expand-contract $old_sha sha256:$digest"
audit_dir=$state_dir/migration-approvals
install -d -o root -g root -m 0700 "$audit_dir"
[[ $(stat -c '%u:%g:%a' "$audit_dir") == 0:0:700 ]] || fail unsafe_audit_directory
[[ ! -e $audit_dir/$sha.json && ! -L $audit_dir/$sha.json ]] || fail audit_record_already_exists
audit_temp=$(mktemp "$audit_dir/.migration-approval-audit.XXXXXXXX") || fail audit_staging_failed
jq -cn --arg candidate_sha "$sha" --arg active_release_sha "$old_sha" \
  --arg bundle_sha256 "$digest" --arg backup_receipt "$backup_receipt" \
  --arg backup_log_sha256 "$backup_log_sha" --arg workflow_actor "$actor" \
  --arg approval "$approval_text" --argjson release_run_id "$run" \
  --argjson release_attempt "$attempt" --argjson artifact_id "$artifact" \
  --argjson approval_workflow_run_id "$approval_run" \
  --argjson pending_migrations "$pending_json" \
  '{schema:1,candidate_sha:$candidate_sha,active_release_sha:$active_release_sha,
    bundle_sha256:$bundle_sha256,release_run_id:$release_run_id,
    release_attempt:$release_attempt,artifact_id:$artifact_id,
    approval_workflow_run_id:$approval_workflow_run_id,workflow_actor:$workflow_actor,
    pending_migrations:$pending_migrations,backup_receipt:$backup_receipt,
    backup_log_sha256:$backup_log_sha256,approval:$approval}' >"$audit_temp"
chmod 0600 "$audit_temp"
sync -f "$audit_temp"
ln -- "$audit_temp" "$audit_dir/$sha.json" || fail audit_record_write_failed
rm -- "$audit_temp"
sync -f "$audit_dir"
audit_temp=
approval_temp=$(mktemp "$approval_dir/.migration-approval.XXXXXXXX") || fail approval_staging_failed
printf '%s\n' "$approval_text" >"$approval_temp"
chmod 0600 "$approval_temp"
sync -f "$approval_temp"
ln -- "$approval_temp" "$approval_file" || fail approval_write_failed
rm -- "$approval_temp"
sync -f "$approval_dir"
approval_temp=
printf 'MIGRATION_APPROVAL_RECORDED sha=%s run=%s attempt=%s artifact=%s migrations=%s backup=%s\n' \
  "$sha" "$run" "$attempt" "$artifact" "$actual_csv" "$backup_receipt"
