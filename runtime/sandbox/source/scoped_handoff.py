"""Fail-closed, exact-allowlist UID-scoped artifact handoff.

Source and destination are distinct private bind mounts. The source helper is
privileged only to read the source; the sink runs as the destination UID and
cannot reach the source. Both walk directory FDs with O_NOFOLLOW.
"""
import base64
import hashlib
import json
import os
import pathlib
import stat
import subprocess

IMAGE = 'python:3.12.8-slim@sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0'
EXACT = frozenset({'src/addpkg/__init__.py', 'src/addpkg/core.py'})
MAX_FILE = 512 * 1024
READER = r'''
import os,sys,json,base64,stat
names=json.loads(sys.stdin.buffer.read()); root=os.open('/source',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW); result={}
for name in names:
 parts=name.split('/');fd=os.dup(root)
 try:
  for component in parts[:-1]:
   nextfd=os.open(component,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);os.close(fd);fd=nextfd
  filefd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
  try:
   st=os.fstat(filefd)
   if not stat.S_ISREG(st.st_mode) or st.st_size==0 or st.st_size>524288:raise ValueError('not a valid artifact')
   with os.fdopen(filefd,'rb',closefd=False) as f:data=f.read(524289)
   if len(data)>524288:raise ValueError('artifact too large')
   result[name]=base64.b64encode(data).decode('ascii')
  finally:os.close(filefd)
 finally:os.close(fd)
print(json.dumps(result,sort_keys=True))
'''
WRITER = r'''
import os,sys,json,base64,hashlib
payload=json.loads(sys.stdin.buffer.read()); root=os.open('/destination',os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW);out=[]
for name in sorted(payload):
 parts=name.split('/');fd=os.dup(root)
 try:
  for component in parts[:-1]:
   try:os.mkdir(component,0o700,dir_fd=fd)
   except FileExistsError:pass
   nextfd=os.open(component,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd);os.close(fd);fd=nextfd
  data=base64.b64decode(payload[name],validate=True)
  filefd=os.open(parts[-1],os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
  try:
   with os.fdopen(filefd,'wb',closefd=False) as f:f.write(data);f.flush();os.fsync(f.fileno())
  finally:os.close(filefd)
  out.append({'path':name,'size':len(data),'sha256':hashlib.sha256(data).hexdigest()})
 finally:os.close(fd)
print(json.dumps(out,sort_keys=True))
'''

def _validate_paths(required, allowed):
    if not isinstance(required, (set, frozenset)) or not isinstance(allowed, (set, frozenset)):
        raise ValueError('required and allowed must be explicit sets')
    for name in required | allowed:
        if not isinstance(name, str) or not name or '\\' in name or any(ord(c) < 32 for c in name):
            raise ValueError('invalid path')
        if name.startswith('/') or any(p in ('', '.', '..') for p in name.split('/')):
            raise ValueError('unsafe relative path')
    if allowed != EXACT or required != EXACT or not required <= allowed:
        raise ValueError('handoff must use exactly the authorized required and allowed paths')

def transfer(source, destination, *, required, allowed, target_uid, target_gid):
    _validate_paths(required, allowed)
    if (target_uid, target_gid) != (11003, 11003):
        raise ValueError('target must be the non-root test-writer UID/GID')
    source, destination = pathlib.Path(source), pathlib.Path(destination)
    if not source.is_absolute() or not destination.is_absolute() or source.is_symlink() or destination.is_symlink():
        raise ValueError('absolute nonsymlink roots required')
    if source.resolve() == destination.resolve() or source.resolve() in destination.resolve().parents or destination.resolve() in source.resolve().parents:
        raise ValueError('workspace roots must be disjoint')
    common=['sudo','-n','docker','run','--rm','-i','--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--memory=64m','--memory-swap=64m','--cpus=0.5','--pids-limit=16']
    readcmd=common+['--cap-add=DAC_READ_SEARCH','--user','0:0','--mount',f'type=bind,src={source},dst=/source,readonly',IMAGE,'python3','-c',READER]
    read=subprocess.run(readcmd,input=json.dumps(sorted(allowed)).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
    if read.returncode:raise RuntimeError('source read rejected: '+read.stderr.decode(errors='replace')[-1000:])
    try: payload=json.loads(read.stdout)
    except (ValueError,UnicodeDecodeError) as e:raise RuntimeError('invalid source response') from e
    if set(payload)!=required:raise RuntimeError('missing required artifacts')
    for v in payload.values():
        raw=base64.b64decode(v,validate=True)
        if not 0<len(raw)<=MAX_FILE:raise RuntimeError('invalid artifact size')
    writecmd=common+['--user',f'{target_uid}:{target_gid}','--mount',f'type=bind,src={destination},dst=/destination',IMAGE,'python3','-c',WRITER]
    written=subprocess.run(writecmd,input=json.dumps(payload).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
    if written.returncode:raise RuntimeError('destination write rejected: '+written.stderr.decode(errors='replace')[-1000:])
    result=json.loads(written.stdout)
    if {x['path'] for x in result}!=required:raise RuntimeError('invalid destination response')
    return result
