#!/usr/bin/env python3
"""Execute the installer entrypoint against a temporary D5 filesystem."""
import json,os,subprocess,tempfile,time
from pathlib import Path
repo=Path(__file__).resolve().parents[2]; installer=repo/'infrastructure/production/blue-green/install.sh'; tx=repo/'infrastructure/production/blue-green/package-transaction.py'

def fixture():
 t=tempfile.TemporaryDirectory(); r=Path(t.name); uid=os.getuid()
 for p,m in [('etc/nasj',0o711),('var/lib/nasj-deploy',0o700),('var/lib/nasj-deploy/logs',0o700),('srv/nasj-releases',0o755),('etc/systemd/system',0o755),('usr/local/sbin',0o755),('usr/local/libexec',0o755),('etc/nginx/conf.d',0o755)]: (r/p).mkdir(parents=True,exist_ok=True);os.chmod(r/p,m)
 rel=r/'srv/nasj-releases'/'old';rel.mkdir();(r/'srv/nasj').symlink_to(rel);(r/'var/lib/nasj-deploy/current').write_text('old digest');(r/'var/lib/nasj-deploy/previous').write_text('prior');(r/'etc/nasj/enable-attested').write_text('');(r/'usr/local/sbin/nasj-deploy').write_text('#!/bin/sh\n');(r/'usr/local/sbin/nasj-deploy').chmod(0o755)
 # isolate host tools which could cause service/routing side effects
 bin=r/'bin';bin.mkdir()
 for name,body in {'systemctl':'#!/bin/sh\necho "$*" >> "$NASJ_TEST_CALLS"\nexit 0\n','systemd-analyze':'#!/bin/sh\nexit 0\n','nginx':'#!/bin/sh\nexit 0\n','ss':'#!/bin/sh\nexit 0\n','rg':'#!/bin/sh\nexit 1\n','df':'#!/bin/sh\necho "Filesystem 1024-blocks Used Available Capacity Mounted on"\necho fake 99999999 1 99999998 1% /\n'}.items():
  f=bin/name;f.write_text(body);f.chmod(0o755)
 env=dict(os.environ,PATH=f"{bin}:/usr/bin:/bin",NASJ_INSTALL_ROOT=str(r),NASJ_INSTALL_TEST_MODE='true',NASJ_INSTALL_TEST_UID=str(uid),NASJ_TEST_CALLS=str(r/'calls'))
 return t,r,env

def run(r,e,*args,extra=None):
 env=e.copy();env.update(extra or {});return subprocess.run([str(installer),*args],env=env,capture_output=True,text=True)

# successful install and repeated upgrade remain inactive/native
for label in ('fresh install','repeated install'):
 t,r,e=fixture()
 out=run(r,e)
 assert out.returncode==0,(label,out.stderr,out.stdout)
 assert (r/'etc/nasj/activation-strategy').read_text().strip()=='native'
 assert (r/'usr/local/sbin/nasj-deploy').read_text()==(repo/'scripts/deploy/deploy.sh').read_text()
 for helper in ('nasj-bluegreen-api','nasj-bluegreen-web','nasj-bluegreen-worker'):
  assert (r/'usr/local/libexec'/helper).stat().st_mode&0o777==0o755
 assert (r/'srv/nasj').resolve().name=='old'
 assert not (r/'etc/nginx/conf.d/nasj-bluegreen-routes.conf').exists()
 assert not (r/'calls').exists()
 if label=='repeated install':
  out=run(r,e);assert out.returncode==0,out.stderr
 t.cleanup()
# Existing native D5 with explicit digest authorization remains package-compatible
# even when the optional attested-only activation marker is absent.
t,r,e=fixture();(r/'etc/nasj/enable-attested').unlink()
out=run(r,e);assert out.returncode==0,(out.stderr,out.stdout)
assert (r/'etc/nasj/activation-strategy').read_text().strip()=='native'
assert (r/'usr/local/sbin/nasj-deploy').read_text()==(repo/'scripts/deploy/deploy.sh').read_text()
t.cleanup()
# Existing D5/package files keep owner/mode; D5 history/releases untouched; rollback idempotent.
t,r,e=fixture(); old=r/'etc/systemd/system/nasj-api@.service';old.write_text('prior unit');old.chmod(0o640);old_deploy=(r/'usr/local/sbin/nasj-deploy').read_text()
assert run(r,e).returncode==0
assert run(r,e,'--rollback').returncode==0 and old.read_text()=='prior unit' and old.stat().st_mode&0o777==0o640
assert (r/'usr/local/sbin/nasj-deploy').read_text()==old_deploy
assert run(r,e,'--rollback').returncode==0
assert (r/'var/lib/nasj-deploy/current').read_text()=='old digest' and (r/'srv/nasj-releases/old').is_dir()
t.cleanup()
# Pending D5 transaction is rejected before package mutation.
t,r,e=fixture();(r/'var/lib/nasj-deploy/pending').write_text('busy')
out=run(r,e);assert out.returncode and 'pending' in out.stderr
assert not (r/'usr/local/libexec/nasj-bluegreen-activate').exists();t.cleanup()
# Occupied canonical D5 lock is rejected.
t,r,e=fixture();lock=r/'var/lib/nasj-deploy/deploy.lock';holder=subprocess.Popen(['bash','-c',f'exec 9>{lock}; flock 9; sleep 5'])
time.sleep(.2);out=run(r,e);holder.terminate();holder.wait();assert out.returncode and 'lock busy' in out.stderr;t.cleanup()
# Failure during replacement and after replacement both restore old files.
for inject in ({'NASJ_INSTALL_FAIL_AT':'2'},{'NASJ_INSTALL_FAIL_VALIDATE':'true'}):
 t,r,e=fixture();old=r/'usr/local/libexec/nasj-bluegreen-activate';old.parent.mkdir(parents=True,exist_ok=True);old.write_text('previous');old.chmod(0o640)
 out=run(r,e,extra=inject);assert out.returncode and old.read_text()=='previous' and old.stat().st_mode&0o777==0o640,(inject,out.stderr)
 t.cleanup()
# Simulate process death after a replacement; next invocation recovers journal under D5 lock.
t,r,e=fixture(); crashed=run(r,e,extra={'NASJ_INSTALL_CRASH_AT':'1'});assert crashed.returncode==86
j=r/'var/lib/nasj-deploy/bluegreen-install/install-transaction.json';assert json.loads(j.read_text())['phase']=='replacing'
out=run(r,e);assert out.returncode==0,out.stderr;assert (r/'etc/nasj/activation-strategy').read_text().strip()=='native';t.cleanup()
with_fixture, root, env = fixture()
with with_fixture:
    assert run(root, env).returncode == 0
    conf = root / 'etc/nasj/deploy.conf'
    conf.write_text('ACTIVATION_STRATEGY=blue-green\n')
    conf.chmod(0o600)
    adapter = root / 'etc/nasj/bluegreen/adapter.json'
    config = json.loads(adapter.read_text())
    config.update(p4_complete=True, ready_timeout=60)
    adapter.write_text(json.dumps(config))
    original = adapter.read_bytes()
    route = root / 'etc/nginx/conf.d/nasj-route.conf'
    route.write_text('# existing active route\n')
    for injected_failure in ({}, {'NASJ_INSTALL_FAIL_VALIDATE': 'true'}):
        result = run(root, env, extra=injected_failure)
        assert (result.returncode != 0) == bool(injected_failure), result.stderr
        assert adapter.read_bytes() == original
        assert conf.read_text() == 'ACTIVATION_STRATEGY=blue-green\n'
        assert route.read_text() == '# existing active route\n'
        assert not (root / 'calls').exists()

print('PASS integrated installer: native install/upgrade, blue-green upgrade preservation, recovery and rollback (simulated)')
