#!/usr/bin/env python3
"""P4.3.0 real C++ build adapter for docker_resource_policy.dispatch."""
import argparse, json, os, pathlib, re, shutil, subprocess, sys, time, uuid, threading, traceback
ROOT=pathlib.Path('/workspace/projects/agent-resource-sandbox')
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import docker_resource_policy as policy
OUT=ROOT/'experiments/p431-final-g0-live-20261129'
RUN_ID=time.strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex[:8]
BASE=ROOT/'tools/third_party/ccache'
SEED=ROOT/'experiments/p4-shared-cache-minimal-20261129/attempt-20261129T022202/seed-cache'
PATCHDIR=ROOT/'experiments/p4-partial-cache-pilots-20261129'
IMAGE='sha256:28c37cb05fcdcde295188ac7ac674bb98ee7c8048b4e9fd0e28045b8edd224ff'
REV='14cda36b68ca5df18f78837e2f0a771009bdbb53'
FLAGS='-G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DDEPS=LOCAL -DCCACHE_DEV_MODE=OFF -DWARNINGS_AS_ERRORS=OFF -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache'
PATCHES={'A':'A-localized-cpp.patch','B':'B-shared-header.patch'}
def run(argv, timeout=15): return subprocess.run(argv,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=timeout,check=False)
def write(p,x): p.write_text(json.dumps(x,sort_keys=True,indent=2)+'\n')
def tree_hash(root):
 import hashlib
 h=hashlib.sha256()
 for p in sorted(root.rglob('*')):
  h.update(p.relative_to(root).as_posix().encode()+b'\0')
  if p.is_symlink(): h.update(b'L'+os.readlink(p).encode())
  elif p.is_file():
   h.update(b'F')
   with p.open('rb') as f:
    for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
  elif p.is_dir(): h.update(b'D')
 return h.hexdigest()

def admission_valid(rows,seed_before,seed_after,parent_removed):
 if not seed_before or seed_before!=seed_after or parent_removed is not True or len(rows)!=2: return False
 if not all(r.get('exit_code')==0 and r.get('ctest_passed') is True and r.get('container_absent') is True and r.get('workspace_removed') is True for r in rows): return False
 try:
  ordered=sorted(rows,key=lambda r:r['launch_started_unix'])
  first,second=ordered
  return (first['finished_unix'] <= second['launch_started_unix'] and
          second['queued_at_unix'] < first['finished_unix'] and
          second['queue_seconds'] >= first['finished_unix']-second['queued_at_unix'] and
          first['launch_started_unix'] < first['finished_unix'] and second['launch_started_unix'] < second['finished_unix'])
 except (KeyError,TypeError): return False

def four_worker_acceptance(rows,seed_before,seed_after,parent_removed,samples,arm="fixed_concurrency",budget=2432,concurrency=4):
 ids={r.get('worker') for r in rows}
 clean=all(r.get('container_absent') is True and r.get('workspace_removed') is True for r in rows)
 contained=all(r.get('limit_verification',{}).get('verified') is True for r in rows)
 intervals=all(isinstance(r.get('launch_started_unix'),(int,float)) and isinstance(r.get('finished_unix'),(int,float)) and r['finished_unix']>r['launch_started_unix'] and isinstance(r.get('queue_seconds'),(int,float)) and r['queue_seconds']>=0 for r in rows)
 telemetry=bool(samples) and all(isinstance(s.get('snapshot'),dict) and s['snapshot'].get('memory_current_bytes') is not None and s['snapshot'].get('memory_peak_bytes') is not None and all(k in s['snapshot'].get('cpu_stat',{}) for k in ('usage_usec','nr_throttled','throttled_usec')) and all(k in s['snapshot'].get('memory_events',{}) for k in ('oom','oom_kill')) and bool(s['snapshot'].get('memory_pressure',{}).get('some')) for s in samples)
 events=sorted([(r['launch_started_unix'],1) for r in rows]+[(r['finished_unix'],-1) for r in rows],key=lambda x:(x[0],x[1])) if intervals else []
 active=peak=0
 for _,v in events: active+=v;peak=max(peak,active)
 reservations_ok=True; reserved=0; reservation_peak=0
 try:
  rev=sorted([(r['launch_started_unix'],1,r['reservation_mb']) for r in rows]+[(r['finished_unix'],-1,r['reservation_mb']) for r in rows],key=lambda x:(x[0],x[1]))
  for _,sign,mb in rev:
   if not isinstance(mb,(int,float)) or mb<=0: raise ValueError('invalid reservation')
   reserved+=sign*mb; reservation_peak=max(reservation_peak,reserved)
   if reserved<0: raise ValueError('negative reservations')
 except (KeyError,TypeError,ValueError): reservations_ok=False
 strategy_ok=peak<=concurrency and (arm=='fixed_concurrency' or (arm=='memory_admission' and reservations_ok and reservation_peak<=budget))
 protocol=ids=={'A1','A2','B1','B2'} and len(rows)==4 and bool(seed_before) and seed_before==seed_after and parent_removed is True and clean and contained and intervals and telemetry and all(r.get('exit_code')==0 or (r.get('oom_verified') is True and str(r.get('error','')).startswith("RuntimeError('build failed rc=")) for r in rows) and strategy_ok
 success=all(r.get('exit_code')==0 and r.get('ctest_passed') is True for r in rows) and len(rows)==4
 return {'protocol_valid':protocol,'workload_success':success,'max_concurrency':peak,'max_reserved_mb':reservation_peak,'strategy_valid':strategy_ok}

def prelaunch(lim):
 event=lim.get('runtime',{}).get('abort_event'); avail=policy._host_mem_available_bytes()
 if (event is not None and event.is_set()) or time.monotonic()>=lim['deadline_monotonic'] or avail is None or avail<8*1024**3:
  if event is not None: event.set()
  raise RuntimeError('prelaunch cancellation, deadline or host reserve violation')

def container_absent_result(inspect):
 """Return true only for Docker's explicit missing-container response."""
 if inspect.returncode == 0: return False
 stderr=inspect.stderr.strip().lower()
 return bool(re.search(r"(?:error:\s*)?no such (?:object|container):",stderr))

def worker(rep,task,arm,lim):
 role=task[3]; worker_id=task[4] if len(task)>4 else role; batch=lim['batch']; base=OUT/RUN_ID/batch/worker_id
 src=base/'src'; work=base/'work'; logs=base/'logs'
 name=f'arsb-p43-{RUN_ID}-{batch}-{worker_id}-{uuid.uuid4().hex[:8]}'
 t0=time.monotonic(); q=lim.get('queued_at_unix',time.time()); started=time.time()
 result={'batch':batch,'worker':worker_id,'patch':role,'arm':arm,'container':name,'queued_at_unix':q,'launch_started_unix':started,'queue_seconds':max(0,started-q)}
 try:
  prelaunch(lim)
  src.mkdir(parents=True); work.mkdir(); logs.mkdir(); work.chmod(0o770); own=run(['sudo','-n','chown','65534:65534',str(work)]);
  if own.returncode: raise RuntimeError('work ownership failed: '+own.stderr)
  ar=subprocess.Popen(['git','-C',str(BASE),'archive',REV],stdout=subprocess.PIPE)
  ex=subprocess.run(['tar','-x','-C',str(src)],stdin=ar.stdout,capture_output=True); ar.wait()
  if ar.returncode or ex.returncode: raise RuntimeError('source extraction failed')
  patch=PATCHDIR/PATCHES[role]
  check=run(['git','-C',str(src),'apply','--reverse','--check',str(patch)])
  if check.returncode: raise RuntimeError(f'{role} reverse patch preflight failed: {check.stderr}')
  applied=run(['git','-C',str(src),'apply','--reverse',str(patch)])
  if applied.returncode: raise RuntimeError(f'{role} reverse patch failed: {applied.stderr}')
  cache=SEED; cachemode=lim.get('cache_mode','shared_readonly'); prep_start=time.monotonic()
  if cachemode=='private_warm':
   cache=base/'private-cache'; shutil.copytree(SEED,cache,symlinks=True); result['cache_copy_bytes']=sum(p.stat().st_size for p in cache.rglob('*') if p.is_file())
   uid,gid=65534,65534
   chown=run(['sudo','-n','chown','-R',f'{uid}:{gid}','--',str(cache)])
   if chown.returncode: raise RuntimeError(f'private cache ownership setup failed: {chown.stderr}')
   mode=run(['sudo','-n','chmod','-R','u+rwX,go-w','--',str(cache)])
   if mode.returncode: raise RuntimeError(f'private cache mode setup failed: {mode.stderr}')
  result['cache_prep_seconds']=time.monotonic()-prep_start; result['cache_mode']=cachemode
  result['cache_initial_hash']=tree_hash(cache)
  if result['cache_initial_hash']!=lim.get('seed_sha256',result['cache_initial_hash']): raise RuntimeError('cache seed mismatch')
  cmd=['sudo','-n','docker','run','-d','--pull=never','--name',name,'--user','65534:65534','--network=none',f"--cpus={lim.get('child_cpus',4)}",f"--memory={lim.get('child_mb',4096)}m",f"--memory-swap={lim.get('child_mb',4096)}m",'--pids-limit=512','--cgroup-parent',lim['parent_slice'],'--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=3g,mode=1777','--mount',f'type=bind,src={src},dst=/src,readonly','--mount',f'type=bind,src={work},dst=/work','--mount',f'type=bind,src={cache},dst=/cache'+(',readonly' if cachemode=='shared_readonly' else ''),'--env','CCACHE_DIR=/cache','--env','CCACHE_BASEDIR=/src','--env','CCACHE_NODIRECT=1']
  if cachemode=='shared_readonly': cmd.extend(['--env','CCACHE_READONLY=true'])
  cmd.extend(['--env','CCACHE_TEMPDIR=/tmp','--env','CCACHE_STATSLOG=/work/ccache-stats.log',IMAGE,'sh','-ceu',f'sleep {int(lim.get("task_timeout",240))+30}'])
  prelaunch(lim)
  cp=run(cmd,20)
  if cp.returncode: raise RuntimeError(cp.stderr or f'docker launch rc={cp.returncode}')
  result['container_started']=True
  cg=policy._container_cgroup(name)
  verify=policy._verify_container_limits(name,pathlib.Path(lim['parent_cgroup']),lim.get('child_mb',4096),cpus=f"{int(lim.get('child_cpus',4)*100000)} 100000",pids='512')
  if not verify.get('verified') or not cg or pathlib.Path(lim['parent_cgroup']) not in cg.parents: raise RuntimeError(f'cgroup isolation verification failed: {verify}')
  result['limit_verification']=verify; result['cgroup']=str(cg); result['cgroup_initial_snapshot']=policy._CGROUP.snapshot(cg)
  if lim.get('verify_cache_mount',False):
   if cachemode=='private_warm':
    script="id; find /cache -type d -exec sh -ceu 'for d do p=\"$d/.arsb-probe-$$\"; printf a > \"$p\"; printf b >> \"$p\"; test \"$(cat \"$p\")\" = ab; rm \"$p\"; done' sh {} +; echo all_dirs_create_update_delete_passed"
    expected='all_dirs_create_update_delete_passed'
   else:
    script="id; test -r /cache; find /cache -type f -exec sh -ceu 'test -r \"$1\"; dd if=\"$1\" of=/dev/null bs=1 count=1 2>/dev/null; echo shared_read_pass' sh {} + | grep -q shared_read_pass; if ( : > /cache/.arsb-probe-$$ ) 2>/dev/null; then echo shared_write_unexpected; exit 1; else echo shared_read_and_write_rejected; fi"
    expected='shared_read_and_write_rejected'
   probe=run(['sudo','-n','docker','exec',name,'sh','-ceu',script],timeout=90)
   result['cache_probe_stdout']=probe.stdout;result['cache_probe_stderr']=probe.stderr;result['cache_probe_rc']=probe.returncode
   if probe.returncode or expected not in probe.stdout: raise RuntimeError('cache mount verification failed: '+probe.stderr)
   result['cache_write_probe']='writable' if cachemode=='private_warm' else 'readable_write_rejected'
  deadline=lim['deadline_monotonic']; phases=[]
  commands=[('build',['sh','-ceu',f'cmake -S /src -B /work/build {FLAGS} && cmake --build /work/build --parallel 4']),('stats',['sh','-ceu','mkdir -p /work/metrics; ccache --show-log-stats > /work/metrics/build-ccache-log-stats.txt; ccache --show-stats > /work/metrics/build-ccache-stats.txt; cp /work/ccache-stats.log /work/metrics/build-ccache-stats.raw']),('ctest',['ctest','--test-dir','/work/build','--output-on-failure'])]
  metrics=base/'metrics'; metrics.mkdir()
  for phase,argv in commands:
   if phase=='ctest' and not (base/'metrics/build-ccache-stats.raw').is_file(): raise RuntimeError('build ccache stats not durably persisted before CTest')
   if time.monotonic()>=deadline: raise TimeoutError('240-second group deadline reached')
   before=policy._CGROUP.snapshot(cg); begin=time.monotonic(); log=logs/f'{phase}.log'
   with log.open('wb') as outf:
    proc=subprocess.Popen(['sudo','-n','docker','exec',name,*argv],stdout=outf,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
    while proc.poll() is None:
     runtime=lim.get('runtime',{}); cancelled=runtime.get('abort_event') is not None and runtime['abort_event'].is_set()
     avail=policy._host_mem_available_bytes(); reserve=lim.get('host_reserve_bytes',8*1024**3)
     breached=avail is None or avail<reserve; timed_out=time.monotonic()>=deadline
     if cancelled or breached or timed_out:
      subprocess.run(['sudo','-n','docker','kill',name],capture_output=True,text=True,timeout=10); proc.wait(timeout=10)
      if cancelled: raise RuntimeError(f'{phase} cancelled')
      if breached: raise RuntimeError(f'{phase} host reserve breach: {avail}')
      raise TimeoutError('240-second group deadline reached')
     time.sleep(.1)
   if time.monotonic()>=deadline: subprocess.run(['sudo','-n','docker','kill',name],capture_output=True,text=True,timeout=10); proc.wait(timeout=10); raise TimeoutError('240-second group deadline reached')
   after=policy._CGROUP.snapshot(cg); phases.append({'phase':phase,'rc':proc.returncode,'elapsed_seconds':time.monotonic()-begin,'cgroup_before':before,'cgroup_after':after,'cgroup_delta':policy._CGROUP.delta(before,after),'log':str(log)})
   if phase=='build': write(metrics/'build-metrics.json',phases[-1])
   if phase=='stats' and proc.returncode==0:
    for fn in ('build-ccache-log-stats.txt','build-ccache-stats.txt','build-ccache-stats.raw'):
     with (metrics/fn).open('wb') as dest:
      cat=subprocess.run(['sudo','-n','docker','exec',name,'cat','/work/metrics/'+fn],stdin=subprocess.DEVNULL,stdout=dest,stderr=subprocess.PIPE,timeout=30)
     if cat.returncode: raise RuntimeError('docker exec metric read failed '+fn+': '+cat.stderr.decode(errors='replace'))
   if phase=='build' and proc.returncode: raise RuntimeError(f'build failed rc={proc.returncode}')
   if phase=='stats' and proc.returncode: raise RuntimeError(f'build stats persistence failed rc={proc.returncode}')
   if phase=='ctest' and proc.returncode: raise RuntimeError(f'ctest failed rc={proc.returncode}')
  result['phases']=phases; result['build_cgroup_metrics']=phases[0]['cgroup_delta']; result['build_ccache_hit_miss']=(base/'metrics/build-ccache-log-stats.txt').read_text(errors='replace'); result['build_ccache_raw_stats']=str(base/'metrics/build-ccache-stats.raw'); result['ctest_passed']=True; result['exit_code']=0
 except Exception as exc:
  if result.get('container_started'):
   try:
    evidence=run(['sudo','-n','docker','inspect','--format','{{json .State}}',name]);result['docker_state_evidence']={'rc':evidence.returncode,'stdout':evidence.stdout,'stderr':evidence.stderr}
    if result.get('cgroup'):
     try: result['cgroup_final_snapshot']=policy._CGROUP.snapshot(pathlib.Path(result['cgroup']))
     except Exception as e: result['cgroup_final_error']=repr(e)
    before=result.get('cgroup_initial_snapshot',{}).get('memory_events',{});after=result.get('cgroup_final_snapshot',{}).get('memory_events',{})
    try: state=json.loads(evidence.stdout) if evidence.returncode==0 else {}
    except (ValueError,TypeError): state={}
    result['oom_verified']=state.get('OOMKilled') is True or (before.get('oom_kill') is not None and after.get('oom_kill') is not None and after['oom_kill']>before['oom_kill'])
   except Exception as e:result['oom_evidence_error']=repr(e)
  if isinstance(exc,TimeoutError) or 'host reserve breach' in str(exc) or 'cgroup isolation verification failed' in str(exc):
   event=lim.get('runtime',{}).get('abort_event')
   if event is not None: event.set()
  result.update(exit_code=1,error=repr(exc),traceback=traceback.format_exc())
 finally:
  result['finished_unix']=time.time(); result['elapsed_seconds']=time.monotonic()-t0
  try:
   inspect=run(['sudo','-n','docker','inspect',name])
   if inspect.returncode==0:
    removed=run(['sudo','-n','docker','rm','-f',name]); result['cleanup']=removed.returncode
    inspect=run(['sudo','-n','docker','inspect',name])
   else: result['cleanup']=0
   result['container_absent']=container_absent_result(inspect)
   if not result['container_absent']: result['cleanup_error']='container absence unverified: '+inspect.stderr
  except Exception as exc: result['container_absent']=False;result['cleanup_error']=repr(exc)
  try:
   for directory in (src,work,base/'private-cache'):
    if directory.exists():
     if directory.is_symlink() or directory.resolve().parent != base.resolve(): raise RuntimeError('unsafe workspace path')
     result.setdefault('workspace_cleanup_rc',[]).append(run(['sudo','-n','rm','-rf','--one-file-system','--',str(directory)]).returncode)
   result['workspace_removed']=not src.exists() and not work.exists() and not (base/'private-cache').exists()
  except Exception as cleanup_error: result['workspace_removed']=False; result['workspace_cleanup_error']=repr(cleanup_error)
  base.mkdir(parents=True,exist_ok=True); write(base/'result.json',result)
 return result

def task_config(arm,cache_mode,child_mb):
 if arm not in ('fixed_concurrency','memory_admission') or cache_mode not in ('private_warm','shared_readonly') or child_mb<=0: raise ValueError('invalid configuration')
 return [(0,1,child_mb,'A','A1'),(1,1,child_mb,'A','A2'),(2,1,child_mb,'B','B1'),(3,1,child_mb,'B','B2')]

def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--arm',choices=['fixed_concurrency','memory_admission'],required=True); ap.add_argument('--cache-mode',choices=['private_warm','shared_readonly'],required=True); ap.add_argument('--parent-cpu',type=int,default=400);ap.add_argument('--parent-mb',type=int,default=8192);ap.add_argument('--child-mb',type=int,default=4096);ap.add_argument('--child-cpus',type=float,default=4);ap.add_argument('--concurrency',type=int,default=4);ap.add_argument('--deadline',type=int,default=240);ap.add_argument('--single-validation',action='store_true');args=ap.parse_args()
 tasks=task_config(args.arm,args.cache_mode,args.child_mb)
 if args.single_validation: tasks=tasks[:1]
 if args.parent_cpu!=400: raise ValueError('parent CPU must be 400 percent')
 if min(args.parent_cpu,args.parent_mb,args.child_cpus,args.concurrency,args.deadline)<=0 or args.child_mb>args.parent_mb: raise ValueError('invalid limits')
 OUT.mkdir(parents=True,exist_ok=True,mode=0o700)
 run_dir=OUT/RUN_ID
 run_dir.mkdir(mode=0o700)
 assert BASE.is_dir() and SEED.is_dir() and all((PATCHDIR/v).is_file() for v in PATCHES.values())
 assert subprocess.check_output(['git','-C',str(BASE),'rev-parse','HEAD'],text=True).strip()==REV
 assert run(['sudo','-n','docker','image','inspect',IMAGE,'--format','{{.Id}}']).stdout.strip()==IMAGE
 assert policy._host_mem_available_bytes()>=8*1024**3
 seed_hash=tree_hash(SEED)
 arm=args.arm; batch=arm+'-'+args.cache_mode; begin=time.monotonic(); deadline=begin+args.deadline; runid='p43'+uuid.uuid4().hex[:8]
 unit=f'arsb-{runid}.slice'
 parent={'unit':unit,'unit_path':str(pathlib.Path('/run/systemd/system')/unit)}
 manifest={'run_id':RUN_ID,'parent_unit':unit,'revision':REV,'image':IMAGE,'seed':str(SEED),'seed_sha256_before':seed_hash,'arm':arm,'cache_mode':args.cache_mode,'resources':{'parent_cpu':args.parent_cpu,'parent_mb':args.parent_mb,'child_cpus':args.child_cpus,'child_mb':args.child_mb,'concurrency':args.concurrency,'deadline':args.deadline,'swap_mb':0,'pids':512},'groups':[]}
 pcg=None
 try:
  parent=policy.create_parent_envelope(runid,args.parent_mb,args.concurrency,512,cpu_quota_percent=args.parent_cpu)
  props=dict(x.split('=',1) for x in parent['properties'].splitlines() if '=' in x); pcg=(pathlib.Path('/sys/fs/cgroup')/props['ControlGroup'].lstrip('/')).resolve(strict=True)
  snap=policy._CGROUP.snapshot(pcg); cpu_max=(pcg/'cpu.max').read_text().strip()
  if snap.get('memory_swap_max_bytes')!=0 or snap.get('memory_max_bytes')!=args.parent_mb*1024**2 or cpu_max!=f'{args.parent_cpu*1000} 100000': raise RuntimeError(f'parent isolation mismatch snapshot={snap} cpu.max={cpu_max} properties={props}')
  limits={'run_id':runid,'memory':args.child_mb,'swap':args.child_mb,'cpus':args.child_cpus,'pids':512,'parent_slice':parent['unit'],'parent_cgroup':str(pcg),'batch':batch,'deadline_monotonic':deadline,'worker_runner':worker,'task_timeout':args.deadline,'cache_mode':args.cache_mode,'child_mb':args.child_mb,'child_cpus':args.child_cpus,'seed_sha256':seed_hash,'verify_cache_mount':True}
  abort=threading.Event(); limits['abort_event']=abort
  stop=threading.Event(); samples=[]
  def sample_parent():
   while not stop.is_set():
    try:
     snap=policy._CGROUP.snapshot(pcg); samples.append({'unix':time.time(),'monotonic':time.monotonic(),'snapshot':snap}); write(run_dir/'parent-samples.json',samples)
    except Exception as exc: samples.append({'error':repr(exc),'unix':time.time()}); abort.set(); stop.set()
    stop.wait(.25)
  sampler=threading.Thread(target=sample_parent,daemon=True); sampler.start()
  try: rows=policy.dispatch(tasks,1,arm,args.concurrency,args.parent_mb,limits)
  finally: stop.set(); sampler.join(timeout=3)
  group={'arm':arm,'parent':parent,'parent_snapshot_before':snap,'parent_cpu_max':cpu_max,'deadline_seconds':args.deadline,'elapsed_seconds':time.monotonic()-begin,'dispatch_records':rows,'parent_samples':samples,'parent_snapshot_after':policy._CGROUP.snapshot(pcg)}
  group['valid']=False
  manifest['groups'].append(group)
 except Exception as exc:
  manifest['parent_or_batch_error']=repr(exc); manifest['parent_or_batch_traceback']=traceback.format_exc()
 finally:
  try:
   policy.remove_parent_envelope(parent)
   check=run(['sudo','-n','systemctl','show',unit,'--property=ActiveState','--value'])
   expected=pathlib.Path('/sys/fs/cgroup/arsb.slice')/unit
   manifest['parent_cleanup_check']={'rc':check.returncode,'state':check.stdout.strip(),'stderr':check.stderr,'unit_file_exists':pathlib.Path(parent['unit_path']).exists(),'cgroup_exists':expected.exists()}
   manifest['parent_removed']=check.returncode==0 and check.stdout.strip()=='inactive' and not pathlib.Path(parent['unit_path']).exists() and not expected.exists() and (pcg is None or not pcg.exists())
  except Exception as exc: manifest['parent_removed']=False; manifest['parent_cleanup_error']=repr(exc)
  manifest['seed_sha256_after']=tree_hash(SEED)
  if manifest['groups']:
   group=manifest['groups'][-1]
   if args.single_validation:
    r=group['dispatch_records']; ok=len(r)==1 and r[0].get('exit_code')==0 and r[0].get('ctest_passed') is True and r[0].get('container_absent') is True and r[0].get('workspace_removed') is True and r[0].get('limit_verification',{}).get('verified') is True and bool(seed_hash) and seed_hash==manifest['seed_sha256_after'] and manifest['parent_removed'] is True
    group.update(protocol_valid=ok,workload_success=ok,validation_only=True)
   else: group.update(four_worker_acceptance(group['dispatch_records'],seed_hash,manifest['seed_sha256_after'],manifest['parent_removed'],group['parent_samples'],args.arm,args.parent_mb,args.concurrency))
   group['valid']=group['protocol_valid'] and group['workload_success']
  manifest['finished_unix']=time.time(); write(run_dir/'manifest.json',manifest)
 if manifest.get('parent_or_batch_error') or not manifest['groups'] or not manifest['groups'][-1].get('protocol_valid'): return 1
 return 0
if __name__=='__main__': sys.exit(main())
