#!/usr/bin/env python3
"""Exploratory common-parent contention pilot for official approximate-load replays.

Runs Dask once and GitHub3 twice concurrently in one project-owned systemd slice.
The source traces and official trace_replay.py are unchanged; this is not a fidelity rerun.
"""
from __future__ import annotations
import argparse, json, os, pathlib, subprocess, time, uuid, shutil

ROOT = pathlib.Path(__file__).resolve().parents[1]
IMAGE = "rust:1.88-bookworm@sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0"
REPLAY = ROOT / "tools/third_party/agentcgroup/agentcg/memcg/multi_tenant_test/trace_replay.py"
TRACES = {
    "dask": ROOT / "tools/third_party/agentcgroup/experiments/all_images_haiku/dask__dask-11628/attempt_1/resources.json",
    "github3a": ROOT / "tools/third_party/agentcgroup/experiments/all_images_haiku/sigmavirus24__github3.py-673/attempt_1/resources.json",
    "github3b": ROOT / "tools/third_party/agentcgroup/experiments/all_images_haiku/sigmavirus24__github3.py-673/attempt_1/resources.json",
}

def run(cmd, **kw):
    if 'input' in kw: kw.pop('stdin', None)
    else: kw.setdefault('stdin', subprocess.DEVNULL)
    return subprocess.run(cmd, capture_output=True, text=True, check=False, **kw)

def cg_snapshot(path):
    def read(name):
        try: return (path / name).read_text().strip()
        except Exception: return None
    ev = {}
    raw = read("memory.events") or ""
    for line in raw.splitlines():
        p=line.split()
        if len(p)==2:
            try: ev[p[0]]=int(p[1])
            except ValueError: pass
    def num(name):
        try: return int(read(name))
        except (TypeError,ValueError): return None
    return {"path":str(path), "memory_current":num("memory.current"), "memory_peak":num("memory.peak"),
            "memory_max":read("memory.max"), "memory_high":read("memory.high"), "memory_swap_max":read("memory.swap.max"), "cpu_max":read("cpu.max"), "pids_max":read("pids.max"),
            "memory_events":ev, "memory_pressure":read("memory.pressure"), "cpu_pressure":read("cpu.pressure"),
            "pids_current":read("pids.current"), "pids_peak":read("pids.peak")}

def systemd_slice(run_id, budget, cpus, pids):
    unit=f"arsb-explore-{run_id}.slice"; path=pathlib.Path('/run/systemd/system')/unit
    text=f"[Unit]\nDescription=ARSB exploratory replay pilot\n\n[Slice]\nMemoryMax={budget}M\nCPUQuota={cpus*100:.0f}%\nTasksMax={pids}\n"
    r=run(["sudo","-n","tee",str(path)],input=text)
    if r.returncode: raise RuntimeError(r.stderr)
    run(["sudo","-n","chmod","0644",str(path)]); r=run(["sudo","-n","systemctl","daemon-reload"])
    if r.returncode: raise RuntimeError(r.stderr)
    r=run(["sudo","-n","systemctl","start",unit])
    if r.returncode: raise RuntimeError(r.stderr)
    props=run(["sudo","-n","systemctl","show",unit,"--property=ControlGroup,MemoryMax,CPUQuotaPerSecUSec,TasksMax","--no-pager"]).stdout
    cg=None
    for line in props.splitlines():
        if line.startswith('ControlGroup='):
            cg=pathlib.Path('/sys/fs/cgroup')/line.split('=',1)[1].lstrip('/')
    if not cg: raise RuntimeError('slice cgroup path unavailable')
    return unit,path,cg,props

def worker_cgroup(name):
    r=run(["sudo","-n","docker","inspect","--format","{{.State.Pid}}",name])
    if r.returncode or not r.stdout.strip().isdigit(): return None
    pid=r.stdout.strip()
    try:
        rows=pathlib.Path(f'/proc/{pid}/cgroup').read_text().splitlines()
        rel=next(x.split(':',2)[2].lstrip('/') for x in rows if x.startswith('0::'))
        p=(pathlib.Path('/sys/fs/cgroup')/rel).resolve(strict=True)
        return p
    except (OSError,StopIteration): return None

def pilot(out, budget, policy, timeout=120):
    out.mkdir(parents=True, exist_ok=True); run_id=uuid.uuid4().hex[:10]
    unit,unit_path,parent,props=systemd_slice(run_id,budget,2,96)
    names=[f"arsb-explore-{run_id}-{r}" for r in TRACES]
    procs={}; samples=[]; started=time.time(); queued=[]; decisions=[]
    try:
        (out/'condition.json').write_text(json.dumps({'budget_mb':budget,'policy':policy,'image':IMAGE,'parent_slice':unit,'parent_cgroup':str(parent),'parent_properties':props,'roles':{k:str(v) for k,v in TRACES.items()},'approximate_load':True,'fidelity_gate_failed_preserved':True},indent=2))
        for role,name in zip(TRACES,names):
            trace=TRACES[role]
            argv=["sudo","-n","docker","run","--pull=never","--name",name,"--network=none","--read-only","--cap-drop=ALL","--security-opt=no-new-privileges","--user","65534:65534","--cgroup-parent",unit,
                  "--mount",f"type=bind,src={trace.parent},dst=/trace,readonly","--mount",f"type=bind,src={REPLAY.parent},dst=/replay,readonly","--tmpfs","/tmp:rw,exec,nosuid,nodev,size=160m,mode=1777","-d",IMAGE,"python3","-I",f"/replay/{REPLAY.name}",f"/trace/{trace.name}","--speed","10","--base-memory-mb","100","--name",role,"--output","/tmp/replay.json"]
            queued.append({'role':role,'name':name,'argv':argv,'queued_at':time.time()})
        (out/'commands.json').write_text(json.dumps(queued,indent=2))
        for item in queued:
            # linux_default/direct-all launches all; fixed concurrency and memory admission gate launch count.
            if policy=='memory_admission' and len(procs)>= (3 if budget>=1536 else 1):
                while procs:
                    time.sleep(.05); collect(out,parent,procs,samples)
                    procs={k:v for k,v in procs.items() if run(["sudo","-n","docker","inspect","--format","{{.State.Running}}",k]).stdout.strip()=='true'}
            if policy=='fixed_concurrency' and len(procs)>=3:
                while procs:
                    time.sleep(.05); collect(out,parent,procs,samples)
                    procs={k:v for k,v in procs.items() if run(["sudo","-n","docker","inspect","--format","{{.State.Running}}",k]).stdout.strip()=='true'}
            r=run(item['argv']); item['launch_returncode']=r.returncode; item['launch_stderr']=r.stderr; item['started_at']=time.time()
            if r.returncode==0:
                item['role'] = next(k for k,v in zip(TRACES,names) if v == item['name'])
                procs[item['name']]=item
        deadline=time.time()+timeout
        while procs and time.time()<deadline:
            collect(out,parent,procs,samples); time.sleep(.05)
            procs={k:v for k,v in procs.items() if run(["sudo","-n","docker","inspect","--format","{{.State.Running}}",k]).stdout.strip()=='true'}
        timed_out=list(procs)
        for name in timed_out: run(["sudo","-n","docker","kill",name])
        for item in queued:
            name=item['name']; w=run(["sudo","-n","docker","wait",name],timeout=10); logs=run(["sudo","-n","docker","logs",name],timeout=10)
            item.update({'exit_code':int(w.stdout.strip()) if w.stdout.strip().isdigit() else -1,'stdout':logs.stdout,'stderr':logs.stderr,'timed_out':name in timed_out,'finished_at':time.time()})
        (out/'results.json').write_text(json.dumps({'condition':{'budget_mb':budget,'policy':policy},'workers':queued,'samples':samples,'makespan_seconds':time.time()-started,'successful_throughput':sum(x.get('exit_code')==0 for x in queued)/(time.time()-started),'timeout_hit':bool(timed_out)},indent=2))
    finally:
        for name in names: run(["sudo","-n","docker","rm","-f",name])
        run(["sudo","-n","systemctl","stop",unit]); run(["sudo","-n","rm","-f",str(unit_path)]); run(["sudo","-n","systemctl","daemon-reload"])
        (out/'parent_final.json').write_text(json.dumps(cg_snapshot(parent),indent=2))

def collect(out,parent,procs,samples):
    row={'at':time.time(),'parent':cg_snapshot(parent),'workers':{}}
    for name,item in procs.items():
        p=worker_cgroup(name); row['workers'][item['role'] if 'role' in item else name]={'name':name,'cgroup':str(p) if p else None,'snapshot':cg_snapshot(p) if p else None}
    samples.append(row)

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--output',type=pathlib.Path,required=True); ap.add_argument('--budget-mb',type=int,required=True); ap.add_argument('--policy',choices=['linux_default','fixed_concurrency','memory_admission'],required=True); a=ap.parse_args()
    if a.output.exists() and any(a.output.iterdir()): raise SystemExit('output must be empty')
    a.output.mkdir(parents=True,exist_ok=True,mode=0o700); pilot(a.output,a.budget_mb,a.policy)
if __name__=='__main__': main()
