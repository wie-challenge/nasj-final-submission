#!/usr/bin/env python3
"""Package completeness/preflight tests; isolated checks do not install on a host."""
import json, shutil, subprocess, tempfile
from pathlib import Path

repo=Path(__file__).resolve().parents[2]
pkg=repo/'infrastructure/production/blue-green'
installer=pkg/'install.sh'
assert subprocess.run([str(installer),'--check-package'],capture_output=True,text=True).stdout.strip()=='PACKAGE_VALID'
files=['adapter.json','nginx-blue-green.conf','recovery-guard.sh','nasj-api@.service','nasj-web@.service','nasj-worker@.service','nasj-bluegreen-api','nasj-bluegreen-web','nasj-bluegreen-worker','nasj-bluegreen-recover.service','package-transaction.py']
for name in files: assert (pkg/name).is_file(), name
cfg=json.loads((pkg/'adapter.json').read_text())
assert cfg['p4_complete'] is False
assert cfg['drain_timeout']==30 and cfg['worker_stop_timeout']==30
unit=(pkg/'nasj-bluegreen-recover.service').read_text()
assert 'ExecStart=/usr/local/libexec/nasj-bluegreen-recovery-guard' in unit
assert 'RuntimeDirectoryPreserve=yes' in unit
assert 'ReadWritePaths=' in unit and ' /run /var/log/nginx /srv\n' in unit
assert 'DefaultDependencies=no' in unit
assert 'After=local-fs.target network.target' in unit
assert 'Before=nginx.service multi-user.target' in unit
assert 'WantedBy=multi-user.target' in unit
assert 'ExecStart' in (pkg/'nasj-api@.service').read_text() and 'ExecStart' in (pkg/'nasj-web@.service').read_text()
worker=(pkg/'nasj-worker@.service').read_text()
assert 'StateDirectory=nasj-bluegreen-worker' in worker
assert 'User=nasj' in worker and 'Group=nasj' in worker
assert 'flock -n /var/lib/nasj-bluegreen-worker/worker.lock' in worker
assert 'flock -n /run/nasj-bluegreen/worker.lock' not in worker
for name in ('nasj-api@.service','nasj-web@.service','nasj-worker@.service'):
    assert 'SuccessExitStatus=143 SIGTERM' in (pkg/name).read_text(), name
installer_text=installer.read_text()
assert "printf 'native\\n'" in installer_text
assert 'systemctl enable nasj-bluegreen-recover.service' in installer_text
assert 'systemctl start' not in installer_text
assert '/etc/nginx/conf.d/' not in installer_text
assert 'unsafe D5 deployment lock ownership or permissions' in installer_text
# Package validation runs before root checks and before any target writes.
with tempfile.TemporaryDirectory() as td:
 root=Path(td); dest=root/'repo'; (dest/'infrastructure/production').mkdir(parents=True)
 shutil.copytree(pkg,dest/'infrastructure/production/blue-green')
 shutil.copytree(repo/'scripts/deploy',dest/'scripts/deploy')
 (dest/'infrastructure/production/blue-green/adapter.json').unlink()
 run=subprocess.run([str(dest/'infrastructure/production/blue-green/install.sh'),'--check-package'],capture_output=True,text=True)
 assert run.returncode!=0 and 'PACKAGE_INCOMPLETE: adapter.json' in run.stderr
print('PASS package completeness, native-default, inert routing/recovery, and missing-file rejection (simulated)')
