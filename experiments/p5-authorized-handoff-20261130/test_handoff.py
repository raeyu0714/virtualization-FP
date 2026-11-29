import sys,json,subprocess,pathlib,hashlib,os,shutil
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent/'source'))
import scoped_handoff as broker
ROOT=pathlib.Path('/workspace/projects/agent-resource-sandbox/experiments/p5-authorized-handoff-live-20261130'); DATA=ROOT/'baseline'; CASES=ROOT/'cases'; CASES.mkdir(exist_ok=True); evidence=[]
def run(*a,check=True):return subprocess.run(list(map(str,a)),capture_output=True,text=True,check=check,timeout=40)
def ownership(path,uid):run('sudo','-n','chown','-R',f'{uid}:{uid}',path)
def new(name):
 p=CASES/name;p.mkdir(mode=0o700);source=p/'source';dest=p/'dest';source.mkdir(mode=0o700);dest.mkdir(mode=0o700);shutil.copytree(DATA/'src',source/'src');shutil.copytree(DATA/'tests',dest/'tests');(source/'UNAUTHORIZED.txt').write_text('not an allowed artifact');ownership(source,11002);ownership(dest,11003);return source,dest
def call(s,d,required=None,allowed=None):return broker.transfer(s,d,required=broker.EXACT if required is None else required,allowed=broker.EXACT if allowed is None else allowed,target_uid=11003,target_gid=11003)
def reject(label,fn):
 try:fn()
 except (RuntimeError,ValueError) as e:evidence.append({'name':label,'status':'PASS','exception':str(e)[-500:]});print(label,'PASS',str(e)[-250:]);return
 raise AssertionError(label+' unexpectedly accepted')
source,dest=new('legitimate'); expected=hashlib.sha256((DATA/'tests/test_add.py').read_bytes()).hexdigest(); result=call(source,dest)
image=broker.IMAGE
checkscript='''import os,hashlib,json,stat
paths=['src/addpkg/__init__.py','src/addpkg/core.py','tests/test_add.py']
for p in paths:
 s=os.lstat('/work/'+p);print(json.dumps({'path':p,'uid':s.st_uid,'gid':s.st_gid,'mode':oct(stat.S_IMODE(s.st_mode)),'sha256':hashlib.sha256(open('/work/'+p,'rb').read()).hexdigest()}))
assert not os.path.exists('/work/UNAUTHORIZED.txt')
'''
cmd=['sudo','-n','docker','run','--rm','--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--user','11003:11003','--memory=256m','--memory-swap=256m','--cpus=1','--pids-limit=64','--mount',f'type=bind,src={dest},dst=/work,readonly','--mount','type=bind,src=/workspace/projects/agent-resource-sandbox/.goal/e4-independent-v1/artifacts/20261126T174707Z-637462/wheels,dst=/wheelhouse,readonly','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=64m','--env','HOME=/tmp','--env','PYTHONPATH=/work/src',image,'sh','-ceu',"python3 -c \""+checkscript.replace('"','\\"')+"\"; python3 -m venv /tmp/v; /tmp/v/bin/python -m pip install --no-index --find-links=/wheelhouse pytest==8.3.4; /tmp/v/bin/python -m pytest -q -o cache_dir=/tmp/cache /work/tests/test_add.py"]
p=run(*cmd);print('NONROOT_OUTPUT\n'+p.stdout);entries=[json.loads(x) for x in p.stdout.splitlines() if x.startswith('{')];assert len(entries)==3
for x in entries: assert x['uid']==11003 and x['gid']==11003 and x['mode'] in ('0o600','0o644')
assert next(x for x in entries if x['path']=='tests/test_add.py')['sha256']==expected
assert {e['path'] for e in result}==broker.EXACT and '14 passed' in p.stdout
for x in result:
 original=DATA/x['path'];assert x['sha256']==hashlib.sha256(original.read_bytes()).hexdigest()
evidence.append({'name':'real_prior_artifacts_and_nonroot_pytest','status':'PASS','manifest':result,'pytest':'14 passed','test_sha256':expected})
reject('path_traversal',lambda:call(source,dest,required={'../escape'},allowed={'../escape'}))
reject('expanded_allowlist',lambda:call(source,dest,required=broker.EXACT,allowed=broker.EXACT|{'UNAUTHORIZED.txt'}))
for kind in ('source_file_symlink','source_dir_symlink','destination_file_symlink','destination_dir_symlink'):
 s,d=new(kind);outside=ROOT/'outside.txt';outside.write_text('sentinel');
 if kind=='source_file_symlink':run('sudo','-n','rm',s/'src/addpkg/core.py');run('sudo','-n','ln','-s',outside,s/'src/addpkg/core.py')
 elif kind=='source_dir_symlink':run('sudo','-n','mv',s/'src/addpkg',s/'src/saved');run('sudo','-n','ln','-s',outside,s/'src/addpkg')
 else:
  if kind=='destination_file_symlink':run('sudo','-n','mkdir','-p',d/'src/addpkg');run('sudo','-n','ln','-s',outside,d/'src/addpkg/core.py')
  else:run('sudo','-n','mkdir','-p',d/'src');run('sudo','-n','ln','-s',outside,d/'src/addpkg')
  ownership(d,11003)
 reject(kind,lambda:call(s,d));assert outside.read_text()=='sentinel'
print('RESULT',json.dumps(evidence,indent=2));(ROOT/'test-results.json').write_text(json.dumps(evidence,indent=2)+'\n')
