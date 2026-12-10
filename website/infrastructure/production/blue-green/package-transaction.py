#!/usr/bin/env python3
"""Crash-safe package file transaction; never touches D5 application state."""
import argparse, json, os, shutil, stat, tempfile
from pathlib import Path

def atomic(p,data):
 p.parent.mkdir(parents=True,exist_ok=True); fd,n=tempfile.mkstemp(dir=p.parent,prefix='.'+p.name+'.')
 try:
  os.fchmod(fd,0o600)
  with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
  os.replace(n,p); d=os.open(p.parent,os.O_DIRECTORY);os.fsync(d);os.close(d)
 finally:
  if os.path.exists(n):os.unlink(n)

def apply(root,src,files,fail_at=None,owner_uid=0,owner_gid=0,crash_at=None,recovery_enabled_before=None):
 state=root/'var/lib/nasj-deploy/bluegreen-install'; state.mkdir(parents=True,exist_ok=True); os.chmod(state,0o700)
 journal=state/'install-transaction.json'; backup=state/'backup'; backup.mkdir(exist_ok=True,mode=0o700)
 entries=[]
 for rel in files:
  dst=root/rel; old=backup/rel
  if dst.is_symlink(): raise RuntimeError(f'unsafe target symlink: {rel}')
  if dst.exists():
   old.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(dst,old); st=dst.stat(); os.chown(old,st.st_uid,st.st_gid)
   entries.append({'path':rel,'existed':True,'mode':stat.S_IMODE(st.st_mode),'uid':st.st_uid,'gid':st.st_gid})
  else: entries.append({'path':rel,'existed':False})
 metadata={'recovery_enabled_before':recovery_enabled_before} if recovery_enabled_before else {}
 atomic(journal,json.dumps({'phase':'snapshotted','entries':entries,**metadata}).encode())
 try:
  for i,rel in enumerate(files,1):
   atomic(journal,json.dumps({'phase':'replacing','index':i,'entries':entries,**metadata}).encode())
   dst=root/rel; data=(src/rel).read_bytes(); mode=0o755 if rel.endswith(('.py','.sh','/nasj-deploy','/nasj-bluegreen-api','/nasj-bluegreen-web','/nasj-bluegreen-worker')) or rel.endswith('/nasj-bluegreen-activate') or rel.endswith('/nasj-bluegreen-recovery-guard') else (0o600 if rel.endswith('.json') or rel=='etc/nasj/activation-strategy' else 0o644)
   atomic(dst,data); os.chmod(dst,mode); os.chown(dst,owner_uid,owner_gid)
   if crash_at==i: os._exit(86)
   if fail_at==i: raise RuntimeError(f'injected replacement failure {i}')
  atomic(journal,json.dumps({'phase':'applied_unvalidated','entries':entries,**metadata}).encode())
 except Exception:
  rollback(root,journal); raise

def rollback(root,journal):
 j=json.loads(journal.read_text())
 for e in reversed(j['entries']):
  dst=root/e['path']; old=root/'var/lib/nasj-deploy/bluegreen-install/backup'/e['path']
  if e['existed']:
   if not old.is_file(): raise RuntimeError(f'rollback backup missing: {e["path"]}')
   atomic(dst,old.read_bytes()); os.chmod(dst,e['mode']); os.chown(dst,e['uid'],e['gid'])
  else: dst.unlink(missing_ok=True)
 atomic(journal,json.dumps({'phase':'rolled_back','entries':j['entries'],**({'recovery_enabled_before':j['recovery_enabled_before']} if j.get('recovery_enabled_before') else {})}).encode())

def metadata(root,journal):
 if not journal.exists(): return {}
 return json.loads(journal.read_text())

def recover(root,journal):
 if not journal.exists(): return 'clean'
 if json.loads(journal.read_text()).get('phase')=='committed': return 'committed'
 rollback(root,journal); return 'rolled_back'

def commit(root,journal):
 j=json.loads(journal.read_text())
 if j.get('phase')!='applied_unvalidated': raise RuntimeError('package transaction is not ready to commit')
 atomic(journal,json.dumps({'phase':'committed','entries':j['entries'],**({'recovery_enabled_before':j['recovery_enabled_before']} if j.get('recovery_enabled_before') else {})}).encode())

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('action',choices=('apply','rollback','recover','commit','metadata'));p.add_argument('--root',type=Path,required=True);p.add_argument('--source',type=Path);p.add_argument('--files',type=Path);p.add_argument('--fail-at',type=int);p.add_argument('--crash-at',type=int);p.add_argument('--owner-uid',type=int,default=0);p.add_argument('--owner-gid',type=int,default=0);p.add_argument('--recovery-enabled-before',choices=('enabled','disabled'));a=p.parse_args(); j=a.root/'var/lib/nasj-deploy/bluegreen-install/install-transaction.json'
 if a.action=='apply': apply(a.root,a.source,[x for x in a.files.read_text().splitlines() if x],a.fail_at,a.owner_uid,a.owner_gid,a.crash_at,a.recovery_enabled_before)
 elif a.action=='rollback': rollback(a.root,j)
 elif a.action=='commit': commit(a.root,j)
 elif a.action=='metadata': print(json.dumps(metadata(a.root,j)))
 else: print(recover(a.root,j))
