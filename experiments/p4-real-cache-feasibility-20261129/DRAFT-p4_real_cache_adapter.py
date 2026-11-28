#!/usr/bin/env python3
"""Bounded P4 concurrent real-project ccache feasibility adapter."""
import concurrent.futures, hashlib, json, os, pathlib, shutil, subprocess, sys, time, uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
SRC=ROOT/'tools/third_party/ccache'; OUT=ROOT/'experiments/p4-real-cache-feasibility-20261129'
IMAGE='rust:1.88-bookworm'; DIGEST='sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0'
CCACHE=ROOT/'ccache-build-formal/ccache'; CHILD='128m'; CPU='0.5'; PIDS='32'; BUDGET='512M'; MAX_ROUNDS=3; BATCH=120

def cmd(a,timeout=10,**kw): return subprocess.run(a,text=True,capture_output=True,timeout=timeout,**kw)
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1048576),b''): h.update(b)
 return h.hexdigest()
def hostmem():
 for l in pathlib.Path('/proc/meminfo').read_text().splitlines():
  if l.startswith('MemAvailable:'): return int(l.split()[1])*1024
def stopcheck():
 if hostmem()<8*1024**3: raise RuntimeError('STOP: host MemAvailable below 8GiB')
def cgroup(path):
 p=pathlib.Path(path)
 def r(n): return (p/n).read_text().strip() if (p/n).exists() else None
 return {x:r(x) for x in ('memory.max','memory.swap.max','cpu.max','pids.max','memory.current','memory.peak','memory.events','cpu.stat')}
def main():
 OUT.mkdir(parents=True,exist_ok=True)
 source_rev=cmd(['git','-C',str(SRC),'rev-parse','HEAD']).stdout.strip()
 dirty=cmd(['git','-C',str(SRC),'status','--porcelain']).stdout.strip()
 if source_rev!='14cda36b68ca5df18f78837e2f0a771009bdbb53' or dirty: raise RuntimeError('source revision/clean check failed')
 if cmd(['sudo','-n','docker','image','inspect',IMAGE],timeout=5).returncode: raise RuntimeError('local pinned image missing')
 sysd=cmd(['sudo','-n','systemd-run','--system','--scope','--unit=p4probe-'+uuid.uuid4().hex[:8],'-p','MemoryMax=512M','-p','MemorySwapMax=0','-p','CPUQuota=200%','-p','TasksMax=80','true'],timeout=10)
 if sysd.returncode: raise RuntimeError('bounded systemd probe failed: '+sysd.stderr)
 # preconfigured test-enabled real project build and suite must fit one strict batch first
 OUT.mkdir(exist_ok=True)
 pre=OUT/'preflight-build'; pre.mkdir(exist_ok=False)
 env=os.environ.copy(); env.update(CCACHE_DIR=str(OUT/'preflight-cache'),CCACHE_BASEDIR='/work',CCACHE_TEMPDIR='/tmp/ccache',CCACHE_NODIRECT='1',LC_ALL='C')
 (OUT/'preflight-cache').mkdir(); (OUT/'tmp').mkdir(exist_ok=True)
 conf=['cmake','-S',str(SRC),'-B',str(pre/'build'),'-G','Ninja','-DCMAKE_BUILD_TYPE=Release','-DENABLE_TESTING=ON','-DENABLE_BENCHMARKS=OFF','-DCMAKE_C_COMPILER_LAUNCHER='+str(CCACHE),'-DCMAKE_CXX_COMPILER_LAUNCHER='+str(CCACHE)]
 (OUT/'preflight-commands.json').write_text(json.dumps({'configure':conf,'build':['cmake','--build',str(pre/'build'),'--parallel','2'],'test':['ctest','--test-dir',str(pre/'build'),'--output-on-failure']},indent=2)+'\n')
 # runner: one batch is 2 simultaneous independent builds; strict 120s total incl queue
 def runround(arm,rn,parent):
  start=time.monotonic(); stopcheck(); rows=[]; failures=[]
  shared=arm=='shared'; cache=OUT/'shared-seed' if shared else OUT/f'private-{rn}'
  if not shared: cache.mkdir()
  workbase=OUT/'rounds'/arm/str(rn); workbase.mkdir(parents=True,exist_ok=False)
  if shared:
   shutil.copytree(OUT/'seed-cache',cache,dirs_exist_ok=True)
   for f in cache.rglob('*'):
    if f.is_file(): f.chmod(0o444)
   cache.chmod(0o555)
  def worker(i):
   stopcheck(); w=workbase/f'worker-{i}'; b=w/'build'; w.mkdir(parents=True)
   # source read-only; all state in this worker's workspace/cache
   cname='p4-'+uuid.uuid4().hex[:12]; log=OUT/'logs'/arm/f'{rn}-{i}.log'; log.parent.mkdir(parents=True,exist_ok=True)
   sharedflag='--env CCACHE_READONLY=true' if shared else ''
   script=f'''set -eu
mkdir -p /tmp/work /tmp/cache /tmp/ccache-tmp
printf 'CGROUP=%s %s %s %s\\n' "$(cat /sys/fs/cgroup/memory.max)" "$(cat /sys/fs/cgroup/memory.swap.max)" "$(cat /sys/fs/cgroup/cpu.max)" "$(cat /sys/fs/cgroup/pids.max)"
cmake -S /src -B /tmp/work/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DCMAKE_C_COMPILER_LAUNCHER=/ccache -DCMAKE_CXX_COMPILER_LAUNCHER=/ccache
cmake --build /tmp/work/build --parallel 2
ctest --test-dir /tmp/work/build --output-on-failure
sha256sum /tmp/work/build/ccache /tmp/work/build/unittest
cat /tmp/ccache.log
'''
   args=['sudo','-n','docker','run','--rm','--name',cname,'--pull=never','--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--user','65534:65534','--memory',CHILD,'--memory-swap',CHILD,'--cpus',CPU,'--pids-limit',PIDS,'--cgroup-parent',parent['unit'],'--tmpfs','/tmp:rw,exec,size=256m','--mount',f'type=bind,src={SRC},dst=/src,readonly','--mount',f'type=bind,src={cache},dst=/tmp/cache,readonly' if shared else f'type=bind,src={cache},dst=/tmp/cache','--mount',f'type=bind,src={CCACHE},dst=/ccache,readonly','--env','CCACHE_DIR=/tmp/cache','--env','CCACHE_BASEDIR=/src','--env','CCACHE_TEMPDIR=/tmp/ccache-tmp','--env','CCACHE_LOGFILE=/tmp/ccache.log','--env','CCACHE_NODIRECT=1']
   if shared: args+=['--env','CCACHE_READONLY=true']
   args += [IMAGE,'sh','-ceu',script]
   proc=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); samples=[]; verified=False; deadline=time.monotonic()+BATCH
   while proc.poll() is None and time.monotonic()<deadline:
    stopcheck()
    ins=cmd(['sudo','-n','docker','inspect','--format','{{.State.Pid}}',cname],timeout=3)
    if ins.returncode==0 and ins.stdout.strip().isdigit():
     pid=int(ins.stdout.strip()); cg=pathlib.Path('/proc')/str(pid)/'cgroup'
     rel=next((x.split('::',1)[1].strip('/') for x in cg.read_text().splitlines() if x.startswith('0::')),None)
     cp=pathlib.Path('/sys/fs/cgroup')/rel if rel else None
     parentcg=pathlib.Path(parent['cgroup']).resolve()
     if not cp or parentcg not in cp.resolve().parents: raise RuntimeError('STOP: child cgroup ancestry verification failed')
     vals=cgroup(cp); expected={'memory.max':str(128*1024**2),'memory.swap.max':str(128*1024**2),'cpu.max':'50000 100000','pids.max':'32'}
     if any(vals.get(k)!=v for k,v in expected.items()): raise RuntimeError('STOP: child cgroup limits mismatch '+repr(vals))
     # Verify parent values on every live sample.
     pv=cgroup(parentcg)
     if pv['memory.max']!=str(512*1024**2) or pv['memory.swap.max']!='0' or pv['pids.max']!='80': raise RuntimeError('STOP: parent cgroup limits mismatch '+repr(pv))
     samples.append({'at':time.time(),'child':vals,'parent':pv}); verified=True
    time.sleep(.1)
   if proc.poll() is None: proc.kill()
   out=proc.communicate(timeout=5)[0]; log.write_text(out)
   rc=proc.returncode
   if not verified: failures.append('no verified live child sample')
   ok=(rc==0 and verified and '100% tests passed' in out and 'CGROUP=134217728 134217728 50000 100000 32' in out)
   rows.append({'worker':i,'exit_code':rc,'valid_build_test':ok,'live_samples':samples,'log':str(log),'log_sha256':sha(log)})
   return rows[-1]
  unit='arsb-p4-'+uuid.uuid4().hex[:10]+'.slice'; unitfile=pathlib.Path('/run/systemd/system')/unit
  text='[Unit]\nDescription=Bounded P4 experiment\n[Slice]\nMemoryMax=512M\nMemorySwapMax=0\nCPUQuota=200%\nTasksMax=80\n'
  q=cmd(['sudo','-n','tee',str(unitfile)],timeout=5,input=text)
  if q.returncode: raise RuntimeError('cannot install bounded slice '+q.stderr)
  cmd(['sudo','-n','chmod','0644',str(unitfile)]); cmd(['sudo','-n','systemctl','daemon-reload'])
  if cmd(['sudo','-n','systemctl','start',unit],timeout=5).returncode: raise RuntimeError('cannot start bounded slice')
  props=cmd(['sudo','-n','systemctl','show',unit,'-p','ControlGroup','-p','MemoryMax','-p','MemorySwapMax','-p','CPUQuotaPerSecUSec','-p','TasksMax','--no-pager'])
  d=dict(x.split('=',1) for x in props.stdout.splitlines() if '=' in x); parent={'unit':unit,'cgroup':'/sys/fs/cgroup'+d['ControlGroup'],'props':d}
  if d.get('MemoryMax')!=str(512*1024**2) or d.get('MemorySwapMax')!='0' or d.get('TasksMax')!='80': raise RuntimeError('parent limits not verified '+repr(d))
  try:
   with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    fs=[pool.submit(worker,i) for i in (1,2)]
    for f in concurrent.futures.as_completed(fs,timeout=BATCH): rows.append(f.result())
  finally:
   cmd(['sudo','-n','systemctl','stop',unit],timeout=10); cmd(['sudo','-n','rm','-f',str(unitfile)],timeout=5); cmd(['sudo','-n','systemctl','daemon-reload'],timeout=5)
  return {'arm':arm,'round':rn,'elapsed_seconds':time.monotonic()-start,'rows':rows,'valid':len(rows)==2 and all(x['valid_build_test'] for x in rows)}
 # seed cache through existing real-project configure/build, one bounded single preparation not counted as round
 seed=OUT/'seed-cache'; seed.mkdir(); (OUT/'seed-build').mkdir()
 report={'source_revision':source_rev,'source_dirty':False,'ccache_sha256':sha(CCACHE),'image':IMAGE+'@'+DIGEST,'host_memavailable_preflight':hostmem(),'limits':{'parent_memory':BUDGET,'parent_swap':'0','parent_cpu':'200%','parent_pids':'80','child_memory':CHILD,'child_swap':CHILD,'child_cpu':CPU,'child_pids':PIDS},'batches':[]}
 envp=os.environ.copy(); envp.update(CCACHE_DIR=str(seed),CCACHE_BASEDIR=str(SRC),CCACHE_NODIRECT='1',CCACHE_TEMPDIR=str(OUT/'tmp'))
 t=time.monotonic(); pr=cmd(['cmake','-S',str(SRC),'-B',str(OUT/'seed-build'),' -G','Ninja'],timeout=2)
 # seed using existing formal command; output goes in a log even if failure
 config=['cmake','-S',str(SRC),'-B',str(OUT/'seed-build'),'-G','Ninja','-DCMAKE_BUILD_TYPE=Release','-DENABLE_TESTING=ON','-DENABLE_BENCHMARKS=OFF','-DCMAKE_C_COMPILER_LAUNCHER='+str(CCACHE),'-DCMAKE_CXX_COMPILER_LAUNCHER='+str(CCACHE)]
 p1=subprocess.run(config,cwd=SRC,env=envp,text=True,capture_output=True,timeout=120); p2=subprocess.run(['cmake','--build',str(OUT/'seed-build'),'--parallel','2'],cwd=SRC,env=envp,text=True,capture_output=True,timeout=120) if not p1.returncode else None
 (OUT/'seed.log').write_text(p1.stdout+'\n'+p1.stderr+'\n'+(p2.stdout+p2.stderr if p2 else ''))
 report['seed_preparation_seconds']=time.monotonic()-t; report['seed_config_rc']=p1.returncode; report['seed_build_rc']=p2.returncode if p2 else None
 (OUT/'STATUS.json').write_text(json.dumps(report,indent=2)+'\n')
 if p1.returncode or not p2 or p2.returncode: raise RuntimeError('real project seed build failed; see seed.log')
 for arm in ('private','shared'):
  valid=0; attempts=0
  while valid<3:
   stopcheck(); attempts+=1
   if time.time()>=time.mktime(time.strptime('2026-11-29 01:11:07','%Y-%m-%d %H:%M:%S')): break
   row=runround(arm,attempts,{'unit':''})
   report['batches'].append(row); (OUT/'batches.jsonl').open('a').write(json.dumps(row)+'\n')
   if row['valid']: valid+=1
   if attempts>=5: break
  report[arm+'_valid_rounds']=valid
  if valid<3: break
 (OUT/'STATUS.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':
 try: main()
 except Exception as e:
  OUT=pathlib.Path(__file__).resolve().parents[1]/'experiments/p4-real-cache-feasibility-20261129'; OUT.mkdir(exist_ok=True,parents=True); (OUT/'failure.txt').write_text(repr(e)+'\n'); raise
