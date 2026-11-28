#!/usr/bin/env python3
"""Bounded official AgentCgroup native replay under project-only cgroups."""
from __future__ import annotations
import argparse, json, os, pathlib, shutil, signal, subprocess, time, uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
REPLAY=ROOT/'tools/third_party/agentcgroup/agentcg/memcg/multi_tenant_test/trace_replay.py'

def read(path,name):
 try:return (path/name).read_text().strip()
 except Exception:return None
def snap(path):
 ev={}
 for line in (read(path,'memory.events') or '').splitlines():
  q=line.split()
  if len(q)==2:
   try:ev[q[0]]=int(q[1])
   except ValueError:pass
 def num(name):
  try:return int(read(path,name))
  except (TypeError,ValueError):return None
 return {'path':str(path),'memory_current':num('memory.current'),'memory_peak':num('memory.peak'),'memory_max':read(path,'memory.max'),'memory_swap_current':num('memory.swap.current'),'memory_swap_peak':num('memory.swap.peak'),'memory_swap_max':read(path,'memory.swap.max'),'memory_events':ev,'memory_pressure':read(path,'memory.pressure'),'cpu_pressure':read(path,'cpu.pressure'),'pids_current':read(path,'pids.current'),'pids_peak':num('pids.peak')}
def write(path,name,value):
 r=subprocess.run(['sudo','-n','tee',str(path/name)],input=str(value),text=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=10)
 if r.returncode: raise RuntimeError(f'write {path/name} failed: {r.stderr.strip()}')
def make_dir(path):
 r=subprocess.run(['sudo','-n','mkdir',str(path)],capture_output=True,text=True,timeout=10)
 if r.returncode: raise RuntimeError(f'mkdir {path} failed: {r.stderr.strip()}')
def make_cgroup(path,max_bytes,swap_bytes,pids=32,cpu_max='100000 100000'):
 make_dir(path)
 write(path,'memory.max',max_bytes); write(path,'memory.swap.max',swap_bytes); write(path,'memory.oom.group',0); write(path,'pids.max',pids); write(path,'cpu.max',cpu_max)
 return snap(path)
def rm_cgroup(path):
 try:
  write(path,'cgroup.kill',1); time.sleep(.1)
  subprocess.run(['sudo','-n','rmdir',str(path)],capture_output=True,timeout=10)
 except Exception: pass
def run_condition(out, label, traces, parent_mb, child_mb, speed=50, base=100, timeout=120):
 out.mkdir(parents=True,exist_ok=False); root=pathlib.Path('/sys/fs/cgroup/arsb.slice')/('arsb-native-'+uuid.uuid4().hex[:12]); make_dir(root)
 children=[]; procs=[]; samples=[]; start=time.time(); start_mono=time.monotonic(); timed_out=False
 try:
  write(root,'memory.max',parent_mb*1024*1024); write(root,'memory.swap.max',0); write(root,'memory.oom.group',0); write(root,'pids.max',96); write(root,'cpu.max','200000 100000')
  available=(read(root,'cgroup.controllers') or '').split()
  enabled=(read(root,'cgroup.subtree_control') or '').split()
  additions=[f'+{x}' for x in ('memory','pids') if x in available and x not in enabled]
  if additions: write(root,'cgroup.subtree_control',' '.join(additions))
  condition={'label':label,'parent':str(root),'parent_memory_mb':parent_mb,'parent_swap_max':0,'child_memory_mb':child_mb,'parent_cpu_max':'200000 100000','child_cpu_max':'100000 100000','child_pids_max':32,'start_method':'sequential subprocess launch; per-worker start offsets recorded','speed':speed,'base_memory_mb':base,'timeout_seconds':timeout,'replay':str(REPLAY),'traces':traces,'official_native_replay':True,'swap_match_paper':False,'swap_note':'paper swap unspecified; this run explicitly uses memory.swap.max=0'}
  (out/'condition.json').write_text(json.dumps(condition,indent=2)+'\n')
  for i,(role,trace) in enumerate(traces.items()):
   c=root/f'worker-{i}'; children.append(c); make_cgroup(c,child_mb*1024*1024,0)
   result=out/f'{role}.json'; log=out/f'{role}.stderr.log'
   cmd=['sudo','-n','python3','-I',str(REPLAY),trace,'--speed',str(speed),'--base-memory-mb',str(base),'--cgroup',str(c),'--name',role,'--output',str(result)]
   p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=open(log,'w'),text=True); launched=time.monotonic(); procs.append((role,p,c,result,cmd,launched))
  deadline=time.time()+timeout
  while any(p.poll() is None for _,p,_,_,_,_ in procs) and time.time()<deadline:
   samples.append({'at':time.time(),'parent':snap(root),'children':{role:snap(c) for role,p,c,r,cmd,launched in procs}}); time.sleep(.1)
  if any(p.poll() is None for _,p,_,_,_,_ in procs):
   timed_out=True
   for role,p,c,r,cmd,launched in procs:
    if p.poll() is None:p.kill()
  for role,p,c,result,cmd,launched in procs:
   try: stdout,_=p.communicate(timeout=5)
   except Exception: p.kill(); stdout,_=p.communicate()
   rec={'role':role,'command':cmd,'launch_offset_s':launched-start,'returncode':p.returncode,'result_exists':result.exists(),'timed_out':timed_out and p.returncode is None,'stdout':stdout[-4000:],'final_cgroup':snap(c)}
   if result.exists():
    try:rec['replay_result']=json.loads(result.read_text())
    except Exception as e:rec['result_parse_error']=str(e)
   (out/(role+'.record.json')).write_text(json.dumps(rec,indent=2)+'\n')
  (out/'results.json').write_text(json.dumps({'condition':condition,'samples':samples,'parent_final':snap(root),'workers':[{ 'role':role,'returncode':p.returncode,'result_exists':r.exists()} for role,p,c,r,cmd,launched in procs],'makespan_seconds':time.time()-start,'throughput_successes_per_second':sum(p.returncode==0 for _,p,_,_,_,_ in procs)/(time.time()-start),'timeout_hit':timed_out},indent=2)+'\n')
 finally:
  for role,p,c,r,cmd,launched in procs:
   if p.poll() is None:p.kill()
  for c in reversed(children):rm_cgroup(c)
  rm_cgroup(root)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--output',type=pathlib.Path,required=True);ap.add_argument('--label',required=True);ap.add_argument('--parent-mb',type=int,required=True);ap.add_argument('--child-mb',type=int,required=True);ap.add_argument('--speed',type=float,default=50);ap.add_argument('--base-mb',type=int,default=100);ap.add_argument('--timeout',type=int,default=120);ap.add_argument('--trace',action='append',nargs=2,metavar=('ROLE','PATH'),required=True);a=ap.parse_args(); run_condition(a.output,a.label,dict(a.trace),a.parent_mb,a.child_mb,a.speed,a.base_mb,a.timeout)
if __name__=='__main__':main()
