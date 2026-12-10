#!/usr/bin/env bash
# Install root-owned at /usr/local/libexec/nasj-ai-ssh-command; force it in authorized_keys.
set -euo pipefail
if [[ "${SSH_ORIGINAL_COMMAND:-}" =~ ^deploy-ai\ ([0-9a-f]{40})\ (sha256:[0-9a-f]{64})(\ --attested)?$ ]]; then
  if [[ -n "${BASH_REMATCH[3]:-}" ]]; then
    exec /usr/bin/sudo -n /usr/local/sbin/nasj-ai-deploy "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}" --attested
  fi
  exec /usr/bin/sudo -n /usr/local/sbin/nasj-ai-deploy "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}"
fi
printf 'Only an immutable NASJ AI deployment command is allowed.\n' >&2
exit 1
