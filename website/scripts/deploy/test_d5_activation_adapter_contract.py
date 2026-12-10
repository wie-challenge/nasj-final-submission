#!/usr/bin/env python3
"""Regression checks for D5's activation-strategy seam and trust ordering."""

from pathlib import Path
import re


script = Path(__file__).with_name("deploy.sh").read_text()

assert 'activation_strategy=${ACTIVATION_STRATEGY:-native}' in script
assert re.search(r"native\)\s+systemctl stop nasj-worker\.service\s+switch_to \"\$release\"", script)
assert 'adapter=/usr/local/libexec/nasj-bluegreen-activate' in script
assert '$(stat -c \'%u:%g:%a\' "$adapter") == 0:0:755' in script
assert 'NASJ_D5_LOCK_FD=9 NASJ_D5_PENDING="$pending"' in script
assert '"$adapter" activate "$old_target" "$release" "$sha" "$digest" 9' in script
assert 'bluegreen_slot() {' in script
assert 'bluegreen_ready() {' in script
assert 'if [[ ${activation_strategy:-native} == blue-green ]]; then\n    bluegreen_ready' in script
assert 'nasj-worker@blue.service' in script and 'nasj-worker@green.service' in script
assert 'legacy_active == false && $blue_active != "$green_active"' in script
assert 'http://127.0.0.1:$api_port/api/health/ready' in script
assert 'http://127.0.0.1:$web_port/' in script
# Native remains the default and still uses its original service/port probes.
assert 'activation_strategy=${ACTIVATION_STRATEGY:-native}' in script
assert 'systemctl is-active --quiet nasj-worker.service || return 1' in script
assert 'http://127.0.0.1:3001/api/health/ready' in script

lock = script.index('flock -w 900 9')
auth = script.index('"$verifier" "$incoming" "$sha" "$digest"')
main_head = script.index('"$verifier" --main-head "$sha"')
migration_pending = script.index('migration_transaction migration_running')
migration_claim = script.index('consume_provenance_claim', migration_pending)
migrate = script.index('node_modules/prisma/build/index.js migrate deploy')
activation_pending = script.index('phase=activating')
activation_claim = script.index('consume_provenance_claim', activation_pending)
adapter = script.index('activate_release\n# Blue-green activation')
assert lock < auth < main_head < migration_pending < migration_claim < migrate
assert activation_pending < activation_claim < adapter
assert script.index('sync -f "$staged_claim/digest"') < script.index('mv -T -- "$staged_claim" "$claims/$sha"')
assert script.index('mv -T -- "$staged_claim" "$claims/$sha"') < script.index('sync -f "$claims"')
assert 'DEPLOY_STAGE_FAILED stage=%s status=%s' in script

# Both strategies remain inside the existing EXIT recovery trap. The existing
# native rollback steps are retained and adapter errors are not ignored.
finish = script[script.index('finish() {'):script.index('trap finish EXIT')]
assert 'if [[ "$switched" == true ]]' in finish
assert 'if [[ "$activation_strategy" == blue-green ]]' in finish
assert 'BLUE_GREEN_RECOVERY_REQUIRED: D5 pending transaction retained' in finish
assert 'BLUE_GREEN_RECOVERY_NOT_NEEDED: no D5 pending transaction' in finish
assert 'if [[ -e "$pending" ]]' in finish
assert 'switch_to "$old_target"' in finish
assert 'ROLLBACK_FAILED: operator intervention required' in finish
assert '\nactivate_release\n' in script
assert re.search(r"activate_release\n# Blue-green activation owns traffic.*?if \[\[ \"\$activation_strategy\" == blue-green \]\]; then\s+switch_to \"\$release\"\s+fi", script, re.S)

print("PASS D5 activation adapter contract")
