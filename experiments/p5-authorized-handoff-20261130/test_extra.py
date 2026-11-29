import pathlib,sys,json,os,subprocess,hashlib
root=pathlib.Path('/workspace/projects/agent-resource-sandbox/experiments/p5-authorized-handoff-live-20261130');sys.path.insert(0,str(root/'source'));import scoped_handoff as b
cases=root/'cases';data=root/'baseline';out=[]
def run(*x):return subprocess.run(list(map(str,x)),capture_output=True,text=True,timeout=30,check=True)
def new(n):
 p=cases/n;p.mkdir(mode=0o700);s=p/'source';d=p/'dest';s.mkdir(mode=0o700);d.mkdir(mode=0o700);run('cp','-a',data/'src',s);run('sudo','-n','chown','-R','11002:11002',s);run('sudo','-n','chown','-R','11003:11003',d);return s,d
def rejected(name,fn):
 try:fn()
 except (RuntimeError,ValueError) as e:print(name,'PASS',str(e)[-200:]);out.append({'name':name,'status':'PASS'});return
 raise AssertionError(name+' unexpectedly accepted')
def call(s,d,required=None,allowed=None,uid=11003):return b.transfer(s,d,required=b.EXACT if required is None else required,allowed=b.EXACT if allowed is None else allowed,target_uid=uid,target_gid=11003)
s,d=new('missing-required');run('sudo','-n','rm',s/'src/addpkg/core.py');rejected('missing_required',lambda:call(s,d))
s,d=new('existing-target');run('sudo','-n','mkdir','-p',d/'src/addpkg');run('sudo','-n','sh','-c','printf protected > "$1"','sh',d/'src/addpkg/core.py');run('sudo','-n','chown','-R','11003:11003',d);rejected('existing_target_no_overwrite',lambda:call(s,d));assert run('sudo','-n','cat',d/'src/addpkg/core.py').stdout=='protected'
for label,path in [('absolute','/etc/passwd'),('dotdot','src/../etc/passwd'),('doubleslash','src//addpkg/core.py'),('nul','src/\x00bad')]:rejected(label,lambda p=path:call(s,d,{p},{p}))
rejected('wrong_uid',lambda:call(s,d,uid=0));print('RESULT',json.dumps(out));(root/'extra-results.json').write_text(json.dumps(out,indent=2)+'\n')
