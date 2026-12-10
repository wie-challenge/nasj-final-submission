#!/usr/bin/env python3
import importlib.util, json, os, tempfile
from pathlib import Path

spec=importlib.util.spec_from_file_location("adapter",Path(__file__).with_name("nasj-bluegreen-activate.py")); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
class Runner:
 def __init__(self, fail=None):
  self.calls=[]; self.fail=fail
  self.active={'nasj-worker.service','nasj-api@blue.service','nasj-web@blue.service','nginx.service'}
 def __call__(self,argv,**kw):
  self.calls.append(argv)
  if len(argv)>2 and argv[0]=='systemctl' and argv[1]=='stop': self.active.difference_update(argv[2:])
  if len(argv)>2 and argv[0]=='systemctl' and argv[1]=='start': self.active.update(argv[2:])
  if self.fail and self.fail(argv):
   if kw.get("check",True): raise m.AdapterError("injected failure")
   class F: returncode=1
   return F()
  class R: returncode=0; stdout=''
  if argv[:2]==['ps','-o']: R.stdout='\n'
  if argv[:2]==['systemctl','is-active'] and argv[-1] not in self.active: R.returncode=3
  return R()
def fixture():
 t=tempfile.TemporaryDirectory(); root=Path(t.name)
 rel=root/'releases'/('a'*40)
 rel.mkdir(parents=True); (rel/'.release.json').write_text(json.dumps({'sha':'a'*40,'worker_protocol':'v1'}));
 old=root/'releases'/'old'; old.mkdir(); (old/'.release.json').write_text(json.dumps({'sha':'c'*40,'worker_protocol':'v1'})); (rel/'.artifact-sha256').write_text('b'*64)
 for release in (old,rel):
  jobs=release/'apps/api/dist/jobs'; jobs.mkdir(parents=True); (jobs/'main.js').write_text('same worker protocol')
  (release/'apps/api/package.json').parent.mkdir(parents=True,exist_ok=True); (release/'apps/api/package.json').write_text('{}')
  (release/'pnpm-lock.yaml').write_text('lock')
 routes=root/'routes'; routes.mkdir(); oldroute=routes/'routes.blue.conf'; oldroute.write_text('old'); active=routes/'routes.active.conf'; active.symlink_to(oldroute)
 pending=root/'pending'; pending.write_text(f"{root}/releases/old\n{rel}\nstrategy=blue-green\nsha={'a'*40}\ndigest=sha256:{'b'*64}\nphase=activating\n")
 os.chmod(pending,0o600)
 c={'release_root':str(root/'releases'),'pending':str(pending),'routes_dir':str(routes),'active_route':str(active),'nginx_config':str(root/'nginx.conf'),'nginx_bin':'/usr/sbin/nginx','runtime_env':str(root/'runtime.env'),'slot_env_dir':str(root/'run'),'ready_timeout':1,'drain_timeout':30,'worker_stop_timeout':1,'nginx_pid_file':str(root/'nginx.pid'),'p4_complete':True,'owner_uid':os.getuid()}
 (root/'nginx.pid').write_text('12345'); (root/'runtime.env').write_text(''); fd=os.open(root/'d5.lock',os.O_CREAT|os.O_RDWR,0o600); import fcntl; fcntl.flock(fd,fcntl.LOCK_EX)
 return t,root,rel,pending,c,fd

def test():
 protocol={'worker_protocol':'nasj-app-worker-v1'}
 assert m.worker_protocol_compatible(Path('/old'),Path('/new'),protocol,protocol)
 for invalid in ({},{'worker_protocol':' '},{'worker_protocol':1},{'worker_protocol':'nasj-app-worker-v2'}):
  assert not m.worker_protocol_compatible(Path('/old'),Path('/new'),protocol,invalid)
 assert not m.worker_protocol_compatible(Path('/old'),Path('/new'),{'worker_protocol':'invalid'},{'worker_protocol':'invalid'})
 assert not m.completion_authorized({'p4_complete':False})
 assert m.completion_authorized({'p4_complete':True})
 assert not m.completion_authorized({})
 t,root,rel,p,c,fd=fixture(); r=Runner(); slot=m.activate(str(root/'releases/old'),str(rel),'a'*40,'b'*64,fd,c,run_cmd=r,allow_completion=True); assert slot=='green'; assert p.read_text().find('phase=activation_complete')>=0; assert c['active_route'] and Path(c['active_route']).resolve().name=='routes.green.conf'; assert any(x[:2]==['systemctl','reload'] for x in r.calls); worker_env=Path(c['slot_env_dir'])/'worker-green.env'; assert f'RELEASE_PATH={rel}' in worker_env.read_text(); assert 'WORKER_PORT=' not in worker_env.read_text(); t.cleanup()
 t,root,rel,p,c,fd=fixture(); r=Runner(lambda a:a[:2]==['systemctl','start']);
 try:m.activate(str(root/'releases/old'),str(rel),'a'*40,'b'*64,fd,c,run_cmd=r,allow_completion=True); raise AssertionError('startup accepted')
 except m.AdapterError: assert 'phase=candidate_starting' in p.read_text()
 t.cleanup()
 t,root,rel,p,c,fd=fixture(); r=Runner(lambda a:a[:2]==['curl','-fsS']);
 try:m.activate(str(root/'releases/old'),str(rel),'a'*40,'b'*64,fd,c,run_cmd=r,allow_completion=True); raise AssertionError('readiness accepted')
 except m.AdapterError: assert 'candidate private readiness timed out' in str(__import__('sys').exc_info()[1])
 t.cleanup()
 t,root,rel,p,c,fd=fixture(); r=Runner(lambda a:a[:2]==['systemctl','stop'] and a[-1]=='nasj-worker.service')
 try:m.activate(str(root/'releases/old'),str(rel),'a'*40,'b'*64,fd,c,run_cmd=r,allow_completion=True); raise AssertionError('worker stop failure accepted')
 except m.AdapterError: assert 'adapter_rolled_back' in p.read_text(); assert 'nasj-worker.service' in r.active; assert 'nasj-worker@green.service' not in r.active
 t.cleanup()
 t,root,rel,p,c,fd=fixture()
 (root/'releases/old/.release.json').write_text(json.dumps({'sha':'c'*40}))
 r=Runner()
 try:m.activate(str(root/'releases/old'),str(rel),'a'*40,'b'*64,fd,c,run_cmd=r,allow_completion=True); raise AssertionError('unknown worker compatibility accepted')
 except m.AdapterError: assert 'worker protocol compatibility is unproven' in str(__import__('sys').exc_info()[1]); assert 'nasj-worker.service' in r.active
 t.cleanup()
 t,root,rel,p,c,fd=fixture(); c['p4_complete']=False; r=Runner()
 try:m.activate(str(root/'releases/old'),str(rel),'a'*40,'b'*64,fd,c,run_cmd=r); raise AssertionError('P4 incomplete accepted')
 except m.AdapterError: assert 'phase=adapter_rolled_back' in p.read_text()
 t.cleanup()
 t,root,rel,p,c,fd=fixture(); p.unlink()
 try:m.activate(str(root/'releases/old'),str(rel),'a'*40,'b'*64,fd,c,run_cmd=Runner(),allow_completion=True); raise AssertionError('missing transaction accepted')
 except FileNotFoundError: pass
 t.cleanup()
 print('PASS blue-green adapter isolated success/failure cases')
if __name__=='__main__':test()
