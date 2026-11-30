import argparse,json,pathlib,sys,time,threading,uuid,concurrent.futures
import p43_workload_adapter_20261129 as a
import docker_resource_policy as policy
import adaptive_admission as adaptive
import adaptive_reservation_only as reservation_only
from types import SimpleNamespace

a.OUT=a.ROOT/'experiments/p631-cache-miss-live-20261130'
a.SEED=a.ROOT/'experiments/p631-cache-miss-stage-20261130/cold-seed'
a.PATCHES["C"]="real-c-ff29a9.patch"
a.PATCHDIR=pathlib.Path(__file__).resolve().parent.parent / "patches"

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--strategy',choices=['R1','R4a','R4b'],required=True);ap.add_argument('--workload',choices=['W1','W2'],required=True);ap.add_argument('--calibration',action='store_true');args=ap.parse_args(); strategy=args.strategy
 cfg={'R1':('fixed_concurrency',2),'R4a':('adaptive_admission',4),'R4b':('adaptive_admission',4)};arm,concurrency=cfg[strategy];sequence={'W1':'AAAA','W2':'CCCC'}[args.workload];tasks=[(i,1,2048,kind,f'{kind}{i+1}') for i,kind in enumerate(sequence)];tasks=tasks[:1] if args.calibration else tasks
 out=a.OUT/a.RUN_ID;out.mkdir(parents=True,exist_ok=False);start=time.monotonic();deadline=start+280;runid='p62'+uuid.uuid4().hex[:8];unit='arsb-'+runid+'.slice';parent={'unit':unit,'unit_path':'/run/systemd/system/'+unit};pcg=None;stop=threading.Event();abort=threading.Event();samples=[];decisions=[];seed=a.tree_hash(a.SEED);profile=json.loads((pathlib.Path(__file__).resolve().parent.parent/'reservation_profile.json').read_text());m={'strategy':strategy,'workload':args.workload,'sequence':sequence,'seed_before':seed,'run_id':a.RUN_ID,'resources':{'parent_mb':2432,'parent_cpu_percent':400,'child_mb':2048,'child_cpus':4,'swap_mb':0,'concurrency':concurrency},'source_revision':a.REV,'image':a.IMAGE,'profile':profile,'start_unix':time.time()}
 try:
  parent=policy.create_parent_envelope(runid,2432,4,512,cpu_quota_percent=400);props=dict(x.split('=',1) for x in parent['properties'].splitlines() if '=' in x);pcg=(pathlib.Path('/sys/fs/cgroup')/props['ControlGroup'].lstrip('/')).resolve(strict=True);snap=policy._CGROUP.snapshot(pcg);cpumax=(pcg/'cpu.max').read_text().strip();assert snap['memory_max_bytes']==2432*1024**2 and snap['memory_swap_max_bytes']==0 and cpumax=='400000 100000';m['parent_before']=snap;m['parent_cpu_max']=cpumax;m['parent']=parent
  def sample():
   while not stop.is_set():
    try:
     s=policy._CGROUP.snapshot(pcg);samples.append({'unix':time.time(),'snapshot':s})
    except Exception as exc:samples.append({'error':repr(exc),'unix':time.time()});abort.set();break
    stop.wait(.25)
  thread=threading.Thread(target=sample,daemon=True);thread.start();limits={'run_id':runid,'memory':2048,'swap':2048,'cpus':4,'pids':512,'parent_slice':parent['unit'],'parent_cgroup':str(pcg),'batch':strategy,'deadline_monotonic':deadline,'worker_runner':a.worker,'task_timeout':280,'cache_mode':'shared_readonly','child_mb':2048,'child_cpus':4,'seed_sha256':seed,'verify_cache_mount':True,'abort_event':abort,'snapshot':lambda:policy._CGROUP.snapshot(pcg)}
  try:
   if strategy in ('R4a','R4b'):
    controller=reservation_only if strategy=='R4a' else adaptive
    if not args.calibration:
     import staged_arrivals
     controller=staged_arrivals.wrap(controller,delay=12)
    rows,decisions=controller.dispatch(tasks,{k:v['reservation_mb'] for k,v in profile['roles'].items()},a.worker,limits)
   else:rows=policy.dispatch(tasks,1,arm,concurrency,2432,limits)
  finally:stop.set();thread.join(timeout=5)
  m['rows']=rows;m['parent_after']=policy._CGROUP.snapshot(pcg);m['elapsed_seconds']=time.monotonic()-start;m['samples']=samples;m['decisions']=decisions
 except Exception as e:
  import traceback;m['error']=repr(e);m['traceback']=traceback.format_exc();abort.set()
 finally:
  stop.set()
  try:
   policy.remove_parent_envelope(parent);ck=a.run(['sudo','-n','systemctl','show',unit,'--property=ActiveState','--value']);m['parent_removed']=ck.returncode==0 and ck.stdout.strip()=='inactive' and not pathlib.Path(parent['unit_path']).exists() and (pcg is None or not pcg.exists())
  except Exception as e:m['parent_removed']=False;m['cleanup_error']=repr(e)
  m['seed_after']=a.tree_hash(a.SEED);m['finished_unix']=time.time();(out/'manifest.json').write_text(json.dumps(m,indent=2,sort_keys=True)+'\n');(out/'admission_decisions.jsonl').write_text(''.join(json.dumps(x,sort_keys=True)+'\n' for x in decisions));(out/'parent-samples.json').write_text(json.dumps(samples,indent=2)+'\n')
 rows=m.get('rows',[]);ok=len(rows)==(1 if args.calibration else 4) and m.get('parent_removed') and m['seed_before']==m['seed_after'] and bool(samples) and all(r.get('container_absent') and r.get('workspace_removed') and r.get('limit_verification',{}).get('verified') and (r.get('exit_code')==0 or (r.get('oom_verified') and str(r.get('error','')).startswith("RuntimeError('build failed rc="))) for r in rows)
 return 0 if ok and not m.get('error') else 1
if __name__=='__main__':sys.exit(main())
