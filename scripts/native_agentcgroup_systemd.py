#!/usr/bin/env python3
"""Bounded native replay using transient systemd worker services."""
from __future__ import annotations
import argparse, json, pathlib, subprocess, time, uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
REPLAY=ROOT/'tools/third_party/agentcgroup/agentcg/memcg/multi_tenant_test/trace_replay.py'
TRACES={
 'stable':ROOT/'tools/third_party/agentcgroup/experiments/all_images_local/tobymao__sqlglot-4415/attempt_1/resources.json',
 'bursty':ROOT/'tools/third_party/agentcgroup/experiments/empirical_study_20260305_full/runs/study_pytorch_ignite_20260305_170357_retry/swebench/resources.json',
 'mixed':ROOT/'tools/third_party/agentcgroup/experiments/all_images_haiku/tobymao__sqlglot-4014/attempt_1/resources.json',
}
def run(cmd, **kw): return subprocess.run(cmd,capture_output=True,text=True,check=False,**kw)
def cg(unit):
 raw=run(['sudo','-n','systemctl','show',unit,'-p','ControlGroup','--value']).stdout.strip().lstrip('/')
 if not raw:return None
 p=pathlib.Path('/sys/fs/cgroup')/raw
 return p if p.is_dir() and p != pathlib.Path('/sys/fs/cgroup') else None
def snap(p):
 def r(n):
  try:return (p/n).read_text().strip()
  except Exception:return None
 ev={}
 for x in (r('memory.events') or '').splitlines():
  q=x.split()
  if len(q)==2:
   try:ev[q[0]]=int(q[1])
   except ValueError:pass
 return {'path':str(p),'memory_current':r('memory.current'),'memory_peak':r('memory.peak'),'memory_max':r('memory.max'),'memory_swap_current':r('memory.swap.current'),'memory_swap_peak':r('memory.swap.peak'),'memory_swap_max':r('memory.swap.max'),'memory_events':ev,'memory_pressure':r('memory.pressure'),'cpu_pressure':r('cpu.pressure'),'cpu_stat':r('cpu.stat'),'pids_current':r('pids.current'),'pids_peak':r('pids.peak')}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--output',type=pathlib.Path,required=True);ap.add_argument('--budget-mb',type=int,choices=[768,1100,1300],required=True);ap.add_argument('--timeout',type=int,default=120);a=ap.parse_args();out=a.output.resolve();out.mkdir(parents=True,exist_ok=False,mode=0o700);run(['sudo','-n','chmod','0777',str(out)])
 rid=uuid.uuid4().hex[:12]; parent=f'arsb-agentcg-native-{rid}.slice'; drop=pathlib.Path('/run/systemd/system')/parent; names={k:f'arsb-agentcg-native-{rid}-{k}.service' for k in TRACES}; started=[]; samples=[]; t0=time.time(); t0_mono=time.monotonic(); parent_cg=None
 try:
  txt=f'[Unit]\nDescription=ARSB bounded native concurrent replay\n\n[Slice]\nMemoryMax={a.budget_mb}M\nMemorySwapMax=0\nCPUQuota=200%\nTasksMax=96\n';q=run(['sudo','-n','tee',str(drop)],input=txt);assert q.returncode==0,q.stderr;run(['sudo','-n','chmod','0644',str(drop)]);assert run(['sudo','-n','systemctl','daemon-reload']).returncode==0;assert run(['sudo','-n','systemctl','start',parent]).returncode==0
  pp=run(['sudo','-n','systemctl','show',parent,'--property=ControlGroup,MemoryMax,MemorySwapMax,CPUQuotaPerSecUSec,TasksMax','--no-pager']).stdout; parent_cg=cg(parent); ps=snap(parent_cg); assert ps['memory_max']==str(a.budget_mb*1024*1024) and ps['memory_swap_max']=='0' and run(['sudo','-n','cat',str(parent_cg/'cpu.max')]).stdout.strip()=='200000 100000',pp
  cond={'parent_budget_mib':a.budget_mb,'worker_budget_mib':1300,'parent_cpu_max':'200000 100000','worker_cpu_max':'100000 100000','parent_swap_max':0,'worker_swap_max':0,'parent_pids_max':96,'worker_pids_max':32,'start_method':'transient services launched sequentially; offsets recorded','traces':{k:str(v) for k,v in TRACES.items()},'systemd_properties':pp};(out/'condition.json').write_text(json.dumps(cond,indent=2)+'\n')
  for role,path in TRACES.items():
   child_unit=names[role]; child_cg=pathlib.Path('/sys/fs/cgroup')/str(parent_cg.relative_to('/sys/fs/cgroup'))/child_unit
   log=out/f'{role}.stderr.log'
   cmd=['sudo','-n','systemd-run','--quiet','--unit='+child_unit,'--slice='+parent,'--property=CPUQuota=100%','--property=MemoryMax=1300M','--property=MemorySwapMax=0','--property=TasksMax=32','python3','-I',str(REPLAY),str(path),'--speed','50','--base-memory-mb','100','--cgroup',str(child_cg),'--name',role,'--output',str(out/f'{role}.json')]
   launch=time.monotonic();q=run(cmd);assert q.returncode==0,q.stderr
   started.append({'role':role,'unit':child_unit,'launch_offset_s':launch-t0_mono,'launch_rc':q.returncode,'argv':cmd,'cgroup':str(child_cg)})
   show=run(['sudo','-n','systemctl','show',child_unit,'--property=ControlGroup,MemoryMax,MemorySwapMax,CPUQuotaPerSecUSec,TasksMax,ActiveState','--no-pager']).stdout; live=snap(child_cg)
   assert live['memory_max']==str(1300*1024*1024) and live['memory_swap_max']=='0' and run(['sudo','-n','cat',str(child_cg/'cpu.max')]).stdout.strip()=='100000 100000' and live['pids_current'] is not None,show
  deadline=time.time()+a.timeout
  while time.time()<deadline:
   workers={};alive=False
   for rec in started:
    active=run(['sudo','-n','systemctl','is-active',rec['unit']]).stdout.strip()=='active';alive|=active; p=cg(rec['unit'])
    workers[rec['role']]={'cgroup':str(p) if p else None,'snapshot':snap(p) if p else None,'active':active,'state':'active' if active and p else ('terminated' if not active else 'missing')}
   samples.append({'at':time.time(),'parent':snap(parent_cg),'workers':workers});
   if not alive:break
   time.sleep(.1)
  for rec in started:
   w=run(['sudo','-n','systemctl','show',rec['unit'],'--property=ExecMainStatus,Result,ControlGroup','--no-pager']).stdout;rec.update({'systemd_result':w,'result_exists':(out/f"{rec['role']}.json").exists()})
  (out/'results.json').write_text(json.dumps({'condition':cond,'samples':samples,'workers':started,'makespan_seconds':time.time()-t0,'successes':sum(r['result_exists'] for r in started)},indent=2)+'\n')
 finally:
  for n in names.values():run(['sudo','-n','systemctl','stop',n],timeout=15)
  run(['sudo','-n','systemctl','reset-failed',*names.values()])
  run(['sudo','-n','systemctl','stop',parent],timeout=15);run(['sudo','-n','rm','-f',str(drop)]);run(['sudo','-n','systemctl','daemon-reload'])
if __name__=='__main__':main()
