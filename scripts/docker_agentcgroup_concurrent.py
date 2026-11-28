#!/usr/bin/env python3
"""Run concurrent official traces in a finite systemd/Docker cgroup."""
from __future__ import annotations
import argparse,json,pathlib,subprocess,time,uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
IMAGE='rust:1.88-bookworm@sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0'
REPLAY=ROOT/'tools/third_party/agentcgroup/agentcg/memcg/multi_tenant_test/trace_replay.py'
TRACES={'dask':ROOT/'tools/third_party/agentcgroup/experiments/all_images_haiku/dask__dask-11628/attempt_1/resources.json','github3a':ROOT/'tools/third_party/agentcgroup/experiments/all_images_haiku/sigmavirus24__github3.py-673/attempt_1/resources.json','github3b':ROOT/'tools/third_party/agentcgroup/experiments/all_images_haiku/sigmavirus24__github3.py-673/attempt_1/resources.json'}
def run(c,timeout=20,**kw):return subprocess.run(c,capture_output=True,text=True,timeout=timeout,check=False,**kw)
def available():
 try:
  d=dict(x.split(':',1) for x in pathlib.Path('/proc/meminfo').read_text().splitlines() if ':' in x);return int(d['MemAvailable'].split()[0])*1024
 except (OSError,KeyError,ValueError):return None
def snap(p):
 def r(n):
  try:return (p/n).read_text().strip()
  except Exception:return None
 def i(n):
  try:return int(r(n))
  except (TypeError,ValueError):return None
 ev={}
 for line in (r('memory.events') or '').splitlines():
  a=line.split()
  if len(a)==2:
   try:ev[a[0]]=int(a[1])
   except ValueError:pass
 return {'path':str(p),'memory_current':i('memory.current'),'memory_peak':i('memory.peak'),'memory_max':r('memory.max'),'memory_swap_current':i('memory.swap.current'),'memory_swap_peak':i('memory.swap.peak'),'memory_swap_max':r('memory.swap.max'),'memory_events':ev,'memory_pressure':r('memory.pressure'),'cpu_pressure':r('cpu.pressure'),'cpu_stat':r('cpu.stat'),'pids_current':r('pids.current'),'pids_peak':i('pids.peak'),'cpu_max':r('cpu.max'),'pids_max':r('pids.max')}
def cg_of(name):
 q=run(['sudo','-n','docker','inspect','--format','{{.State.Pid}}',name])
 if q.returncode or not q.stdout.strip().isdigit():return None
 try:
  rel=next(x.split(':',2)[2].lstrip('/') for x in pathlib.Path('/proc/'+q.stdout.strip()+'/cgroup').read_text().splitlines() if x.startswith('0::'))
  return pathlib.Path('/sys/fs/cgroup')/rel
 except (OSError,StopIteration):return None
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--output',type=pathlib.Path,required=True);ap.add_argument('--budget-mb',type=int,choices=[768,1100,1300,8192,10240],required=True);ap.add_argument('--mix',choices=['paper','stable-mixed','bursty-mixed','high-memory-mixed'],default='paper');ap.add_argument('--timeout',type=int,default=120);a=ap.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False,mode=0o700);run(['sudo','-n','chmod','0777',str(out)])
 worker_mib=6144 if a.mix=='high-memory-mixed' else 1300
 reserve=8*1024**3
 initial=available()
 if initial is None or initial < a.budget_mb*1024*1024+reserve:raise SystemExit(f'host headroom insufficient: {initial}')
 rid=uuid.uuid4().hex[:12];unit=f'arsb-agentcg-{rid}.slice';drop=pathlib.Path('/run/systemd/system')/unit
 if a.mix=='paper':traces=dict(TRACES)
 elif a.mix=='stable-mixed':traces={'stable':ROOT/'tools/third_party/agentcgroup/experiments/all_images_local/tobymao__sqlglot-4415/attempt_1/resources.json','bursty':ROOT/'tools/third_party/agentcgroup/experiments/empirical_study_20260305_full/runs/study_pytorch_ignite_20260305_170357_retry/swebench/resources.json','mixed':ROOT/'tools/third_party/agentcgroup/experiments/all_images_haiku/tobymao__sqlglot-4014/attempt_1/resources.json'}
 else:traces={'stable':ROOT/'tools/third_party/agentcgroup/experiments/all_images_local/tobymao__sqlglot-4415/attempt_1/resources.json','bursty':ROOT/'tools/third_party/agentcgroup/experiments/empirical_study_20260305_full/runs/study_pytorch_ignite_20260305_170357_retry/swebench/resources.json','high_memory':ROOT/'tools/third_party/agentcgroup/experiments/batch_swebench_18tasks/Medical_Bio_Hard/attempt_1/resources.json'}
 names={k:f'arsb-agentcg-{rid}-{k}' for k in traces};records=[];samples=[];parent=None;timed=[];breach=None;start=time.time()
 try:
  txt=f'[Unit]\nDescription=ARSB bounded AgentCgroup concurrent Docker replay\n\n[Slice]\nMemoryMax={a.budget_mb}M\nMemorySwapMax=0\nCPUQuota=200%\nTasksMax=96\n';assert run(['sudo','-n','tee',str(drop)],input=txt).returncode==0;run(['sudo','-n','chmod','0644',str(drop)]);assert run(['sudo','-n','systemctl','daemon-reload']).returncode==0;assert run(['sudo','-n','systemctl','start',unit]).returncode==0
  pr=run(['sudo','-n','systemctl','show',unit,'--property=ControlGroup,MemoryMax,MemorySwapMax,CPUQuotaPerSecUSec,TasksMax','--no-pager']);pp=dict(x.split('=',1) for x in pr.stdout.splitlines() if '=' in x);parent=pathlib.Path('/sys/fs/cgroup')/pp['ControlGroup'].lstrip('/');ps=snap(parent);assert pp['MemoryMax']==str(a.budget_mb*1024*1024) and pp['MemorySwapMax']=='0' and ps['cpu_max']=='200000 100000' and ps['pids_max']=='96',{'properties':pr.stdout,'snapshot':ps}
  condition={'parent_mib':a.budget_mb,'worker_mib':worker_mib,'speed':50,'base_mib':100,'mix':a.mix,'swap_max':0,'cpu_quota':'200% parent, 100% worker','pids_parent':96,'pids_worker':32,'initial_mem_available':initial,'reserve_bytes':reserve,'systemd_properties':pr.stdout,'image':IMAGE,'traces':{k:str(v) for k,v in traces.items()},'replay':str(REPLAY)};(out/'condition.json').write_text(json.dumps(condition,indent=2)+'\n')
  for role,path in traces.items():
   cmd=['sudo','-n','docker','run','--pull=never','--name',names[role],'--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--user','65534:65534','--cgroup-parent',unit,'--mount',f'type=bind,src={path.parent},dst=/trace,readonly','--mount',f'type=bind,src={REPLAY.parent},dst=/replay,readonly','--mount',f'type=bind,src={out},dst=/out','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=160m,mode=1777','--memory',f'{worker_mib}m','--memory-swap',f'{worker_mib}m','--cpus','1','--pids-limit','32','-d',IMAGE,'python3','-I',f'/replay/{REPLAY.name}',f'/trace/{path.name}','--speed','50','--base-memory-mb','100','--name',role,'--output',f'/out/{role}.json'];records.append({'role':role,'name':names[role],'argv':cmd,'launch_at':time.time()});(out/f'{role}.command.json').write_text(json.dumps(cmd,indent=2)+'\n')
  for rec in records:
   q=run(rec['argv'],timeout=30);rec['launch_rc']=q.returncode;rec['launch_err']=q.stderr;assert q.returncode==0,q.stderr
  for rec in records:
   cg=cg_of(rec['name']);assert cg and parent in cg.parents, f'escaped parent {cg}';cs=snap(cg);assert cs['memory_max']==str(worker_mib*1024*1024) and cs['memory_swap_max']=='0' and cs['cpu_max']=='100000 100000' and cs['pids_max']=='32',str(cs)
  while time.time()<start+a.timeout:
   workers={};running=False
   for rec in records:
    alive=run(['sudo','-n','docker','inspect','--format','{{.State.Running}}',rec['name']]).stdout.strip()=='true';running|=alive;cg=cg_of(rec['name']);workers[rec['role']]={'cgroup':str(cg) if cg else None,'snapshot':snap(cg) if cg else None,'running':alive}
   pa=snap(parent);av=available();samples.append({'at':time.time(),'host_available':av,'parent':pa,'workers':workers})
   if av is None or av<reserve:breach=f'host MemAvailable below reserve: {av}';timed=[r['role'] for r in records if run(['sudo','-n','docker','inspect','--format','{{.State.Running}}',r['name']]).stdout.strip()=='true'];break
   if not running:break
   time.sleep(.1)
  for role in timed:run(['sudo','-n','docker','kill',names[role]])
  for rec in records:
   w=run(['sudo','-n','docker','wait',rec['name']],timeout=20);logs=run(['sudo','-n','docker','logs',rec['name']],timeout=10);rec.update({'exit_code':int(w.stdout.strip()) if w.stdout.strip().isdigit() else -1,'wait_error':w.stderr,'stdout':logs.stdout,'stderr':logs.stderr,'timed_out':rec['role'] in timed,'result_exists':(out/f"{rec['role']}.json").exists()})
  (out/'results.json').write_text(json.dumps({'condition':condition,'workers':records,'samples':samples,'safety_breach':breach,'makespan_s':time.time()-start,'success_count':sum(x['exit_code']==0 for x in records)},indent=2)+'\n')
 finally:
  for n in names.values():run(['sudo','-n','docker','rm','-f',n],timeout=15)
  if parent is not None:(out/'parent_final.json').write_text(json.dumps(snap(parent),indent=2)+'\n')
  run(['sudo','-n','systemctl','stop',unit],timeout=15);run(['sudo','-n','rm','-f',str(drop)]);run(['sudo','-n','systemctl','daemon-reload'])
if __name__=='__main__':main()
