#!/usr/bin/env python3
import argparse, hashlib, json, os, pathlib, signal, subprocess, sys, time
CGROOT=pathlib.Path('/sys/fs/cgroup/arsb.slice')
SUDO=os.geteuid()!=0

def read(p):
    try:return pathlib.Path(p).read_text().strip()
    except Exception as e:return 'UNAVAILABLE:'+repr(e)
def write_cg(p,v):
    if SUDO: subprocess.run(['sudo','-n','sh','-c','printf %s "$1" > "$2"','sh',v,str(p)],check=True)
    else:p.write_text(v)
def mkdir_cg(p):
    if SUDO:subprocess.run(['sudo','-n','mkdir',str(p)],check=True)
    else:p.mkdir()
def rmdir_cg(p):
    if SUDO:subprocess.run(['sudo','-n','rmdir',str(p)],check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    else:
        try:p.rmdir()
        except:pass
def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''):h.update(b)
    return h.hexdigest()
def events(p):
    d={}
    for l in read(p/'memory.events').splitlines():
        x=l.split()
        if len(x)==2:
            try:d[x[0]]=int(x[1])
            except:pass
    return d
def limits(p):
    keys=['cgroup.procs','cpu.max','memory.max','memory.high','memory.swap.max','pids.max','cgroup.controllers','cgroup.subtree_control']
    return {k:read(p/k) for k in keys}
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--trace',required=True); ap.add_argument('--role',required=True); ap.add_argument('--out',required=True); ap.add_argument('--replay',required=True); ap.add_argument('--speed',type=float,default=10); ap.add_argument('--base',type=float,default=100); ap.add_argument('--timeout',type=int,default=120); a=ap.parse_args()
    out=pathlib.Path(a.out); out.mkdir(parents=True,exist_ok=False); cg=CGROOT/f'arsb-trace-{a.role}-{time.time_ns()}'; child=cg/'worker'; made=[]; proc=None; samples=[]; meta={'role':a.role,'source':str(pathlib.Path(a.trace).resolve()),'source_sha256':sha(a.trace),'official_replay':str(pathlib.Path(a.replay).resolve()),'speed_factor':a.speed,'base_memory_mb':a.base,'timeout_s':a.timeout,'started_epoch':time.time()}
    try:
        mkdir_cg(cg); made.append(cg); write_cg(cg/'cgroup.subtree_control','+memory +pids'); mkdir_cg(child); made.append(child)
        meta['parent_limits_initial']=limits(cg); meta['child_limits_initial']=limits(child)
        cmd=['python3','-I',a.replay,a.trace,'--cgroup',str(child),'--speed',str(a.speed),'--base-memory-mb',str(a.base),'--name',a.role,'--output',str(out/'replay.json')]
        (out/'command.txt').write_text(' '.join(cmd)+'\n'); (out/'metadata.json').write_text(json.dumps(meta,indent=2))
        stdout=open(out/'stdout.log','w'); stderr=open(out/'stderr.log','w'); proc=subprocess.Popen(cmd,cwd='/tmp',stdout=stdout,stderr=stderr,start_new_session=True); t0=time.monotonic()
        while True:
            samples.append({'epoch':time.time(),'relative_s':time.monotonic()-t0,'memory_current':read(child/'memory.current'),'memory_peak':read(child/'memory.peak'),'memory_events':events(child),'memory_pressure':read(child/'memory.pressure'),'cpu_pressure':read(child/'cpu.pressure'),'pids_current':read(child/'pids.current')})
            rc=proc.poll()
            if rc is not None:break
            if time.monotonic()-t0>a.timeout:
                meta['timeout_hit']=True; os.killpg(proc.pid,signal.SIGKILL); break
            time.sleep(.05)
        try:rc=proc.wait(timeout=5)
        except subprocess.TimeoutExpired:rc=None
        stdout.close(); stderr.close(); meta.update({'returncode':rc,'finished_epoch':time.time(),'parent_limits_final':limits(cg),'child_limits_final':limits(child),'memory_events_final':events(child),'sample_count':len(samples)})
    except Exception as e:meta['setup_or_run_error']=repr(e)
    finally:
        if proc and proc.poll() is None:
            try:os.killpg(proc.pid,signal.SIGKILL); proc.wait(timeout=5)
            except:pass
        (out/'metadata.json').write_text(json.dumps(meta,indent=2))
        with open(out/'cgroup_samples.jsonl','w') as f:
            for s in samples:f.write(json.dumps(s)+'\n')
        for p in reversed(made):
            try:
                if p==child and read(p/'cgroup.procs') not in ('','UNAVAILABLE'):write_cg(p/'cgroup.kill','1')
                rmdir_cg(p)
            except:pass
    return 0 if meta.get('returncode')==0 and not meta.get('timeout_hit') else 1
if __name__=='__main__':sys.exit(main())
