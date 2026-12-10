#!/usr/bin/env bash
# Forced command for the separate read-only inspector and migration approver keys.
set -euo pipefail
user=$(id -un)
case "$user" in
  nasj-migration-inspect) allowed=inspect ;;
  nasj-migration-approve) allowed=authorize ;;
  *) echo 'Migration operator identity rejected.' >&2; exit 1 ;;
esac
command=${SSH_ORIGINAL_COMMAND:-}
if [[ $allowed == inspect && $command =~ ^inspect\ ([0-9a-f]{40})\ ([a-f0-9]{64})\ ([1-9][0-9]*)\ ([1-9][0-9]*)\ ([1-9][0-9]*)$ ]]; then
  exec /usr/bin/sudo -n /usr/local/sbin/nasj-migration-approval inspect \
    "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[3]}" \
    "${BASH_REMATCH[4]}" "${BASH_REMATCH[5]}"
fi
if [[ $allowed == authorize && $command =~ ^authorize\ ([0-9a-f]{40})\ ([a-f0-9]{64})\ ([1-9][0-9]*)\ ([1-9][0-9]*)\ ([1-9][0-9]*)\ ([0-9a-f]{40})\ ([A-Za-z0-9_-]{1,120}(,[A-Za-z0-9_-]{1,120})*)\ ([A-Za-z0-9-]{1,39})\ ([1-9][0-9]*)$ ]]; then
  exec /usr/bin/sudo -n /usr/local/sbin/nasj-migration-approval authorize \
    "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[3]}" \
    "${BASH_REMATCH[4]}" "${BASH_REMATCH[5]}" "${BASH_REMATCH[6]}" \
    "${BASH_REMATCH[7]}" "${BASH_REMATCH[9]}" "${BASH_REMATCH[10]}"
fi
echo 'Only the assigned migration operator command is allowed.' >&2
exit 1
