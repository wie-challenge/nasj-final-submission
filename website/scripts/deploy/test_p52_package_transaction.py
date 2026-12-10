#!/usr/bin/env python3
import importlib.util, os, tempfile
from pathlib import Path
p=Path(__file__).resolve().parents[2]/'infrastructure/production/blue-green/package-transaction.py'
s=importlib.util.spec_from_file_location('tx',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
with tempfile.TemporaryDirectory() as td:
 r=Path(td); src=r/'src';src.mkdir(); target=r/'etc/example';target.parent.mkdir();target.write_text('old');target.chmod(0o640)
 (src/'etc').mkdir();(src/'etc/example').write_text('new'); files=['etc/example']
 try:m.apply(r,src,files,1,os.getuid(),os.getgid())
 except RuntimeError:pass
 assert target.read_text()=='old' and target.stat().st_mode&0o777==0o640
 journal=r/'var/lib/nasj-deploy/bluegreen-install/install-transaction.json'
 m.apply(r,src,files,owner_uid=os.getuid(),owner_gid=os.getgid(),recovery_enabled_before='disabled');assert target.read_text()=='new'
 m.commit(r,journal);assert m.metadata(r,journal)['recovery_enabled_before']=='disabled'
 m.rollback(r,journal);assert target.read_text()=='old' and m.metadata(r,journal)['recovery_enabled_before']=='disabled'
 m.rollback(r,journal);assert target.read_text()=='old' and m.metadata(r,journal)['recovery_enabled_before']=='disabled'
 assert not (r/'srv').exists()
print('PASS simulated package snapshot, replacement failure recovery, rollback and repeat rollback')
