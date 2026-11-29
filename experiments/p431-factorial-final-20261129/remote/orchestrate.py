#!/usr/bin/env python3
"""Run frozen db857f8 pilot runner in rotating order, stop on infra error."""
import datetime,hashlib,json,pathlib,subprocess,time,sys,os
ROOT=pathlib.Path('/workspace/projects/agent-resource-sandbox'); stage=ROOT/'experiments/p431-g123-db857f8-stage/scripts'; live=ROOT/'experiments/p431-final-g0-live-20261129'; out=ROOT/'experiments/p431-factorial-final-20261129';out.mkdir(parents=True,exist_ok=True)
expected={'cgroup_metrics.py':'d3e29fab6735d02f02c5157f71a8bfca499d124c5fc1782015a25ec2509e8647','docker_resource_policy.py':'6d6f04b5ad283320acc6f5143516c8c3aca196077c92553674fea180ac8acd0d','p43_workload_adapter_20261129.py':'26f91df5154a7b235cfce98975056691c242e0420c8ba04f310b043f9f9aba83'}
cfg={'G0':('fixed_concurrency','private_warm'),'G1':('memory_admission','private_warm'),'G2':('fixed_concurrency','shared_readonly'),'G3':('memory_admission','shared_readonly')}
# Global deadline fixed at user request; five minutes reserved for delivery.
cutoff=1795975896 # 85 minutes after original preflight
status={'baseline':'db232ff9b79907cf6d79b5fa4b0c5c9425b9e5f9','started':datetime.datetime.now().astimezone().isoformat(),'cutoff_unix':cutoff,'batches':[],'state':'running'}
def save():
 p=out/'status.json';tmp=out/'status.tmp';tmp.write_text(json.dumps(status,indent=2)+'\n');tmp.replace(p)
def fail(reason): status.update(state='stopped',reason=reason);save();sys.exit(1)
def audit(p,arm,cache):
 d=json.loads(p.read_text());g=d['groups'][0];r=g['dispatch_records'];s=g['parent_snapshot_before'];assert d['arm']==arm and d['cache_mode']==cache and g['protocol_valid'] is True and len(r)==4
 assert g['parent_cpu_max']=='400000 100000' and s['memory_max_bytes']==2432*1024**2 and s['memory_swap_max_bytes']==0 and d['parent_removed'] and d['seed_sha256_before']==d['seed_sha256_after']
 ev=[]
 for x in r:
  assert x.get('limit_verification',{}).get('verified') and x.get('container_absent') and x.get('workspace_removed') and x.get('cache_probe_rc')==0 and 'uid=65534' in x.get('cache_probe_stdout','') and 'gid=65534' in x.get('cache_probe_stdout','')
  assert ('all_dirs_create_update_delete_passed' if cache=='private_warm' else 'shared_read_and_write_rejected') in x['cache_probe_stdout']
  ev += [(x['launch_started_unix'],1,x['reservation_mb']),(x['finished_unix'],-1,x['reservation_mb'])]
  if x.get('exit_code')!=0:
   assert x.get('oom_verified') and str(x.get('error','')).startswith("RuntimeError('build failed rc=")
   assert x['cgroup_final_snapshot']['memory_events']['oom_kill']>x['cgroup_initial_snapshot']['memory_events']['oom_kill'] and json.loads(x['docker_state_evidence']['stdout'])['OOMKilled'] is True
  else: assert x.get('ctest_passed') is True
  for log in (p.parent/(arm+'-'+cache)/x['worker']/'logs').glob('*.log'):
   assert 'permission denied' not in log.read_text(errors='replace').lower()
 active=reserve=peak=maxreserve=0
 for _,v,n in sorted(ev,key=lambda e:(e[0],e[1])):
  active+=v;reserve+=v*n;assert active>=0 and reserve>=0;peak=max(peak,active);maxreserve=max(maxreserve,reserve)
 assert active==reserve==0 and peak<=4 and (arm!='memory_admission' or maxreserve<=2432)
 assert g['elapsed_seconds']<=300 and g['parent_samples']
 return {'valid':True,'workload_success':g['workload_success'],'duration':g['elapsed_seconds'],'peak':peak,'max_reserved_mb':maxreserve,'oom_workers':sum(bool(x.get('oom_verified')) for x in r)}
for n in expected:
 if hashlib.sha256((stage/n).read_bytes()).hexdigest()!=expected[n]:fail('frozen source hash mismatch '+n)
save()
for roundno in range(2,6):
 order=['G0','G1','G2','G3'];k=(roundno-2)%4;order=order[k:]+order[:k]
 for group in order:
  if time.time()+310>cutoff:fail('absolute treatment cutoff reached')
  arm,cache=cfg[group];before=set(live.glob('*/manifest.json'));label=f'r{roundno}-{group}';cmd=['timeout','--signal=TERM','--kill-after=5s','295s',sys.executable,'-I',str(stage/'p43_workload_adapter_20261129.py'),'--arm',arm,'--cache-mode',cache,'--parent-cpu','400','--parent-mb','2432','--child-mb','2048','--child-cpus','4','--concurrency','4','--deadline','280'];entry={'round':roundno,'group':group,'command':cmd,'started':datetime.datetime.now().astimezone().isoformat()};status['batches'].append(entry);save()
  with (out/(label+'.stdout')).open('wb') as stdout,(out/(label+'.stderr')).open('wb') as stderr: result=subprocess.run(cmd,stdout=stdout,stderr=stderr,stdin=subprocess.DEVNULL,cwd=ROOT)
  entry['exit_code']=result.returncode;new=set(live.glob('*/manifest.json'))-before
  if len(new)!=1:save();fail(label+' missing/ambiguous manifest: '+str(len(new)))
  p=new.pop();entry['manifest']=str(p);save()
  try:
   assert result.returncode==0
   entry.update(audit(p,arm,cache))
   ps=subprocess.run(['sudo','-n','docker','ps','-a','--format','{{.Names}}'],capture_output=True,text=True,timeout=10,check=True)
   assert not any(x.startswith('arsb-p43-') for x in ps.stdout.splitlines())
  except Exception as e:entry['audit_error']=repr(e);save();fail(label+' infrastructure/measurement/cleanup error: '+repr(e))
  save()
status.update(state='complete',finished=datetime.datetime.now().astimezone().isoformat());save()
