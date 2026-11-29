#!/usr/bin/env python3
"""P4.3.0 real C++ build adapter for docker_resource_policy.dispatch."""
import json, os, pathlib, re, shutil, subprocess, sys, time, uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import docker_resource_policy as policy
OUT=ROOT/'experiments/p43-workload-adapter-20261129'
BASE=ROOT/'tools/third_party/ccache'
SEED=ROOT/'experiments/p4-shared-cache-minimal-20261129/attempt-20261129T022202/seed-cache'
PATCHDIR=ROOT/'experiments/p4-partial-cache-pilots-20261129'
IMAGE='sha256:28c37cb05fcdcde295188ac7ac674bb98ee7c8048b4e9fd0e28045b8edd224ff'
REV='14cda36b68ca5df18f78837e2f0a771009bdbb53'
FLAGS='-G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DDEPS=LOCAL -DCCACHE_DEV_MODE=OFF -DWARNINGS_AS_ERRORS=OFF -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache'
PATCHES={'A':'A-localized-cpp.patch','B':'B-shared-header.patch'}
def run(argv, timeout=15): return subprocess.run(argv,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=timeout,check=False)
def write(p,x): p.write_text(json.dumps(x,sort_keys=True,indent=2)+'\n')
def worker(rep,task,arm,lim):
 role=task[3]; batch=lim['batch']; base=OUT/batch/role
 src=base/'src'; work=base/'work'; logs=base/'logs'
 src.mkdir(parents=True); work.mkdir(); logs.mkdir()
 work.chmod(0o777)
 # Apply previously audited patch in reverse to a private source tree.
 ar=subprocess.Popen(['git','-C',str(BASE),'archive',REV],stdout=subprocess.PIPE)
 ex=subprocess.run(['tar','-x','-C',str(src)],stdin=ar.stdout,capture_output=True); ar.wait()
 if ar.returncode or ex.returncode: raise RuntimeError('source extraction failed')
 patch=PATCHDIR/PATCHES[role]
 check=run(['git','-C',str(src),'apply','--reverse','--check',str(patch)])
 if check.returncode: raise RuntimeError(f'{role} reverse patch preflight failed: {check.stderr}')
 applied=run(['git','-C',str(src),'apply','--reverse',str(patch)])
 if applied.returncode: raise RuntimeError(f'{role} reverse patch failed: {applied.stderr}')
 name=f'arsb-p43-{batch}-{role}-{uuid.uuid4().hex[:8]}'
 cmd=['sudo','-n','docker','run','-d','--pull=never','--name',name,'--network=none','--cpus=4','--memory=4g','--memory-swap=4g','--pids-limit=512','--cgroup-parent',lim['parent_slice'],'--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=3g,mode=1777','--mount',f'type=bind,src={src},dst=/src,readonly','--mount',f'type=bind,src={work},dst=/work','--mount',f'type=bind,src={SEED},dst=/cache,readonly','--env','CCACHE_DIR=/cache','--env','CCACHE_BASEDIR=/src','--env','CCACHE_NODIRECT=1','--env','CCACHE_READONLY=true','--env','CCACHE_TEMPDIR=/tmp','--env','CCACHE_STATSLOG=/work/ccache-stats.log',IMAGE,'sh','-ceu','sleep 210']
 t0=time.monotonic(); q=lim.get('queued_at_unix',time.time()); started=time.time(); result={'batch':batch,'worker':role,'arm':arm,'container':name,'queued_at_unix':q,'launch_started_unix':started,'queue_seconds':max(0,started-q),'argv':cmd}
 cp=run(cmd,20)
 if cp.returncode: result.update(exit_code=cp.returncode,error=cp.stderr); return result
 try:
  cg=policy._container_cgroup(name)
  verify=policy._verify_container_limits(name, pathlib.Path(lim['parent_cgroup']),4096,cpus='400000 100000',pids='512')
  if not verify.get('verified') or not cg or pathlib.Path(lim['parent_cgroup']) not in cg.parents: raise RuntimeError(f'cgroup isolation verification failed: {verify}')
  result['limit_verification']=verify; result['cgroup']=str(cg)
  deadline=lim['deadline_monotonic']; phases=[]
  for phase,argv in [('build',['sh','-ceu',f'cmake -S /src -B /work/build {FLAGS} && cmake --build /work/build --parallel 4']),('ctest',['ctest','--test-dir','/work/build','--output-on-failure']),('stats',['sh','-ceu','ccache --show-stats --show-log-stats; cat /work/ccache-stats.log'])]:
   if time.monotonic()>=deadline: raise TimeoutError('180-second group deadline reached')
   before=policy._CGROUP.snapshot(cg); begin=time.monotonic(); log=logs/f'{phase}.log'
   proc=subprocess.Popen(['sudo','-n','docker','exec',name,*argv],stdout=log.open('wb'),stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
   while proc.poll() is None:
    avail=policy._host_mem_available_bytes()
    if avail is None or avail<8*1024**3: run(['sudo','-n','docker','kill',name]); proc.wait(); raise RuntimeError(f'host MemAvailable reserve breach: {avail}')
    if time.monotonic()>=deadline: run(['sudo','-n','docker','kill',name]); proc.wait(); raise TimeoutError('180-second group deadline reached')
    time.sleep(.5)
   after=policy._CGROUP.snapshot(cg); row={'phase':phase,'rc':proc.returncode,'elapsed_seconds':time.monotonic()-begin,'cgroup_before':before,'cgroup_after':after,'cgroup_delta':policy._CGROUP.delta(before,after),'log':str(log)}; phases.append(row)
   if proc.returncode: raise RuntimeError(f'{phase} failed rc={proc.returncode}')
  stats=(logs/'stats.log').read_text(errors='replace')
  result.update(phases=phases,stats_log=str(work/'ccache-stats.log'),stats_summary=stats,ctest_passed='100% tests passed' in (logs/'ctest.log').read_text(errors='replace'),exit_code=0)
 except Exception as exc: result.update(exit_code=1,error=repr(exc))
 finally:
  result['finished_unix']=time.time(); result['elapsed_seconds']=time.monotonic()-t0
  result['cleanup']=run(['sudo','-n','docker','rm','-f',name]).returncode
  write(base/'result.json',result)
 return result
def main():
 OUT.mkdir(exist_ok=True,mode=0o700)
 if any(p.name not in {'runner.stdout','runner.stderr'} for p in OUT.iterdir()): raise RuntimeError(f'output directory contains prior run artifacts: {OUT}')
 assert BASE.is_dir() and SEED.is_dir() and all((PATCHDIR/v).is_file() for v in PATCHES.values())
 assert subprocess.check_output(['git','-C',str(BASE),'rev-parse','HEAD'],text=True).strip()==REV
 assert run(['sudo','-n','docker','image','inspect',IMAGE,'--format','{{.Id}}']).stdout.strip()==IMAGE
 assert policy._host_mem_available_bytes()>=8*1024**3
 manifest={'revision':REV,'image':IMAGE,'seed':str(SEED),'arms':['fixed_concurrency','memory_admission'],'groups':[]}
 for arm in manifest['arms']:
  batch=arm; begin=time.monotonic(); deadline=begin+180; runid='p43'+uuid.uuid4().hex[:8]
  parent=policy.create_parent_envelope(runid,4096,2,512)
  try:
   props=dict(x.split('=',1) for x in parent['properties'].splitlines() if '=' in x); pcg=(pathlib.Path('/sys/fs/cgroup')/props['ControlGroup'].lstrip('/')).resolve(strict=True)
   snap=policy._CGROUP.snapshot(pcg)
   if snap.get('memory_swap_max_bytes')!=0 or snap.get('memory_max_bytes')!=4096*1024**2: raise RuntimeError(f'parent isolation mismatch {snap}')
   limits={'run_id':runid,'memory':4096,'swap':4096,'cpus':4,'pids':512,'parent_slice':parent['unit'],'parent_cgroup':str(pcg),'batch':batch,'deadline_monotonic':deadline,'worker_runner':worker,'task_timeout':180}
   tasks=[(0,1,4096,'A'),(1,1,4096,'B')]
   rows=policy.dispatch(tasks,1,arm,2,4096,limits)
   group={'arm':arm,'parent':parent,'parent_snapshot_before':snap,'deadline_seconds':180,'elapsed_seconds':time.monotonic()-begin,'dispatch_records':rows,'parent_snapshot_after':policy._CGROUP.snapshot(pcg)}
   group['valid']=len(rows)==2 and all(r.get('exit_code')==0 and r.get('cleanup')==0 and r.get('ctest_passed') for r in rows)
   manifest['groups'].append(group); write(OUT/'manifest.json',manifest)
   if not group['valid']: break
  finally:
   policy.remove_parent_envelope(parent)
  if not manifest['groups'][-1]['valid']: break
 manifest['finished_unix']=time.time(); write(OUT/'manifest.json',manifest)
if __name__=='__main__': main()
