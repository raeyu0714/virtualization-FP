import importlib.util
import pathlib
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
ADAPTER_PATH = ROOT / "scripts/p43_workload_adapter_20261129.py"
POLICY_PATH = ROOT / "scripts/docker_resource_policy.py"

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module

@pytest.fixture
def adapter(monkeypatch, tmp_path):
    policy = load("p43_test_policy", POLICY_PATH)
    module = load("p43_test_adapter", ADAPTER_PATH)
    module.policy = policy
    module.OUT = tmp_path
    module.RUN_ID = "test-run"
    module.BASE = tmp_path / "base"
    module.SEED = tmp_path / "seed"
    module.PATCHDIR = tmp_path / "patches"
    module.FLAGS = "test-flags"
    module.PATCHES = {"A": "A.patch", "B": "B.patch"}
    return module, policy, monkeypatch, tmp_path

def worker_setup(a, monkeypatch, tmp_path):
    a.BASE.mkdir(); a.SEED.mkdir(); a.PATCHDIR.mkdir()
    (a.PATCHDIR / "A.patch").touch()
    monkeypatch.setattr(a.subprocess, "Popen", lambda *args, **kwargs: SimpleNamespace(stdout=None, returncode=0, poll=lambda: 0, wait=lambda **kw: 0))
    monkeypatch.setattr(a.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, "", ""))
    monkeypatch.setattr(a, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, "", ""))
    monkeypatch.setattr(a.policy, "_container_cgroup", lambda name: tmp_path / "cg")
    monkeypatch.setattr(a.policy, "_verify_container_limits", lambda *args, **kwargs: {"verified": True})
    monkeypatch.setattr(a.policy, "_container_cgroup", lambda name: tmp_path / "cg")
    monkeypatch.setattr(a.policy._CGROUP, "snapshot", lambda path: {"cpu_usec": 1})
    monkeypatch.setattr(a.policy._CGROUP, "delta", lambda *args: {"cpu_usec": 1})
    monkeypatch.setattr(a.policy, "_host_mem_available_bytes", lambda: 16 * 1024**3)

def test_worker_normal_command_is_not_killed(adapter):
    a, _, m, t = adapter; worker_setup(a,m,t)
    m.setattr(a, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, "", ""))
    def fake_popen(argv, **kwargs):
        if "ccache --show-log-stats" in argv[-1]:
            d=t/"test-run/b/A/work/metrics"; d.mkdir(parents=True,exist_ok=True)
            (d/"build-ccache-stats.raw").write_text("raw"); (d/"build-ccache-log-stats.txt").write_text("Hits: 1 / 3\nMisses: 2 / 3\n")
            (d/"build-ccache-stats.txt").write_text("Hits: 1 Misses: 2")
        return SimpleNamespace(stdout=None, returncode=0, poll=lambda: 0, wait=lambda **kw: 0)
    m.setattr(a.subprocess, "Popen", fake_popen)
    kills=[]
    original=a.run
    def fake(argv, *args, **kwargs):
        if "kill" in argv: kills.append(argv)
        return original(argv, *args, **kwargs)
    m.setattr(a.subprocess, "run", fake)
    result=a.worker(0,(0,1,4096,"A"),"memory_admission",{"batch":"b","parent_slice":"p","parent_cgroup":str(t),"deadline_monotonic":time.monotonic()+10})
    assert not kills
    assert result["exit_code"] == 0, result.get("error")

def test_worker_timeout_before_start_does_not_kill(adapter):
    a, _, m, t = adapter; worker_setup(a,m,t); kills=[]
    m.setattr(a.subprocess,"run",lambda argv,*args,**kwargs: (kills.append(argv) if "kill" in argv else None) or subprocess.CompletedProcess(argv,0,"", ""))
    result=a.worker(0,(0,1,4096,"A"),"memory_admission",{"batch":"b","parent_slice":"p","parent_cgroup":str(t),"deadline_monotonic":0})
    assert not kills and result["exit_code"] != 0

def test_worker_timeout_during_execution_kills_container(adapter):
    a, _, m, t = adapter; worker_setup(a,m,t); kills=[]
    clock_state={"exec_started":False}
    m.setattr(a.time,"monotonic",lambda: 2 if clock_state["exec_started"] else 0)
    class Proc:
        stdout=None
        returncode=None
        def poll(self): return None
        def wait(self, **kw): self.returncode=-9; return -9
    def popen(argv,**kwargs):
        if 'archive' in argv: return SimpleNamespace(stdout=None,returncode=0,wait=lambda **kw:0)
        clock_state["exec_started"]=True
        return Proc()
    m.setattr(a.subprocess,"Popen",popen)
    m.setattr(a.subprocess,"run",lambda argv,*args,**kwargs: (kills.append(argv) if "kill" in argv else None) or subprocess.CompletedProcess(argv,0,"", ""))
    event=threading.Event()
    result=a.worker(0,(0,1,4096,"A"),"memory_admission",{"batch":"b","parent_slice":"p","parent_cgroup":str(t),"deadline_monotonic":1,"runtime":{"abort_event":event}})
    assert kills and result["exit_code"] != 0 and event.is_set()

def test_dispatch_no_launch_after_cancel(monkeypatch):
    policy=load("p43_cancel_policy",POLICY_PATH); launched=[]
    def worker(rep,task,arm,limits):
        launched.append(task[0]); limits["runtime"]["abort_event"].set()
        return {"exit_code":1,"elapsed_seconds":0}
    monkeypatch.setattr(policy,"_run_one",worker)
    records=policy.dispatch([(0,1,1),(1,1,1),(2,1,1)],1,"memory_admission",1,8,{"run_id":"x"})
    assert launched == [0]
    assert len(records)==3 and any("abort" in r.get("error","") for r in records)

def test_worker_persists_build_metrics_before_ctest(adapter):
    a, _, m, t = adapter; worker_setup(a,m,t)
    events=[]
    class Proc:
        returncode=0
        stdout=None
        def poll(self): return 0
        def wait(self, **kw): return 0
    def popen(argv,**kw):
        if "ccache --show-log-stats" in argv[-1]:
            d=t/"test-run/b/A/work/metrics"; d.mkdir(parents=True,exist_ok=True)
            (d/"build-ccache-stats.raw").write_text("raw"); (d/"build-ccache-log-stats.txt").write_text("Hits: 1 / 3\nMisses: 2 / 3\n")
            (d/"build-ccache-stats.txt").write_text("Hits: 1 Misses: 2")
        return Proc()
    m.setattr(a.subprocess,"Popen",popen)
    m.setattr(a.policy._CGROUP, "snapshot", lambda path: {"cpu_usec": 1})
    m.setattr(a.policy._CGROUP, "delta", lambda *args: {"cpu_usec": 1})
    m.setattr(a.policy, "_host_mem_available_bytes", lambda: 16 * 1024**3)
    def runner(argv,*args,**kwargs):
        if "docker" in argv and "run" in argv: return subprocess.CompletedProcess(argv,0,"id"," ")
        if "docker" in argv and "exec" in argv:
            if "ctest" in argv: assert (t/"test-run/b/A/metrics/build-ccache-stats.raw").exists()
            # stats stage emulates durable raw metrics writes
            if "ccache --show-log-stats" in argv[-1]:
                d=t/"test-run/b/A/work/metrics"; d.mkdir(parents=True,exist_ok=True); (d/"build-ccache-stats.raw").write_text("raw"); (d/"build-ccache-log-stats.txt").write_text("Hits: 1 / 3\nMisses: 2 / 3\n")
            return subprocess.CompletedProcess(argv,0,"","")
        return subprocess.CompletedProcess(argv,0,"","")
    m.setattr(a.subprocess,"run",runner)
    m.setattr(a, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args[0],0,"",""))
    result=a.worker(0,(0,1,4096,"A"),"memory_admission",{"batch":"b","parent_slice":"p","parent_cgroup":str(t),"deadline_monotonic":time.monotonic()+10})
    assert result["exit_code"] == 0, result.get("error")

def test_worker_initialization_exception_still_records_and_cleans(adapter):
    a, _, m, t = adapter
    a.BASE.mkdir(); a.SEED.mkdir(); a.PATCHDIR.mkdir()
    m.setattr(a.policy, "_host_mem_available_bytes", lambda: 16 * 1024**3)
    m.setattr(a, "run", lambda argv, *args, **kwargs: subprocess.CompletedProcess(argv, 1 if "inspect" in argv else 0, "", "No such container"))
    result=a.worker(0,(0,1,1,"A"),"memory_admission",{"batch":"b","deadline_monotonic":time.monotonic()+10,"runtime":{"abort_event":threading.Event()}})
    assert result["exit_code"] != 0
    assert "source extraction failed" in result["error"]
    assert (t/"test-run/b/A/result.json").is_file()

def test_admission_requires_overlap_and_real_queue(adapter):
    a,_,_,_=adapter
    rows=[dict(launch_started_unix=1,finished_unix=3,queued_at_unix=0,queue_seconds=1,exit_code=0,ctest_passed=True,container_absent=True,workspace_removed=True),dict(launch_started_unix=3,finished_unix=5,queued_at_unix=0,queue_seconds=3,exit_code=0,ctest_passed=True,container_absent=True,workspace_removed=True)]
    assert a.admission_valid(rows,"hash","hash",True)
    overlap=[dict(r) for r in rows];overlap[1]["launch_started_unix"]=2
    assert not a.admission_valid(overlap,"hash","hash",True)
    noqueue=[dict(r) for r in rows];noqueue[1]["queued_at_unix"]=3
    assert not a.admission_valid(noqueue,"hash","hash",True)
    for before,after,parent in [("","",True),("a","b",True),("a","a",False)]: assert not a.admission_valid(rows,before,after,parent)
    for field in ("container_absent","workspace_removed"):
        invalid=[dict(r) for r in rows];invalid[1][field]=False
        assert not a.admission_valid(invalid,"hash","hash",True)

def test_real_dispatch_overlap_and_admission_serialization(monkeypatch):
    policy=load("p43_overlap_policy",POLICY_PATH)
    for arm, expected in (("fixed_concurrency",2),("memory_admission",1)):
        state={"active":0,"peak":0}; lock=threading.Lock(); spans=[]
        def fake(rep,task,arm,limits):
            begin=time.monotonic()
            with lock: state["active"]+=1;state["peak"]=max(state["peak"],state["active"])
            time.sleep(.08)
            with lock: state["active"]-=1;spans.append((begin,time.monotonic()))
            return {"exit_code":0,"elapsed_seconds":time.monotonic()-begin}
        monkeypatch.setattr(policy,"_run_one",fake)
        records=policy.dispatch([(0,1,4096),(1,1,4096)],1,arm,2,4096,{"run_id":"unit"})
        assert len(records)==2 and state["peak"]==expected
        overlap=min(x[1] for x in spans)-max(x[0] for x in spans)
        assert (overlap>0)==(arm=="fixed_concurrency")

def test_external_abort_prevents_dispatch(monkeypatch):
 policy=load('p43_external_abort',POLICY_PATH); event=threading.Event();event.set(); launched=[]
 monkeypatch.setattr(policy,'_run_one',lambda *args: launched.append(args))
 records=policy.dispatch([(0,1,1),(1,1,1)],1,'memory_admission',2,2,{'run_id':'mock','abort_event':event})
 assert not launched and len(records)==2 and all('abort' in r.get('error','') for r in records)

@pytest.mark.parametrize('arm,mode',[(x,y) for x in ('fixed_concurrency','memory_admission') for y in ('private_warm','shared_readonly')])
def test_four_mode_actual_worker_argv_and_cleanup(adapter,arm,mode):
    a, _, m, t = adapter; worker_setup(a,m,t); (a.SEED/'entry').write_text('seed'); launch=[];paths=[]
    def fake_run(argv,*args,**kwargs):
        if 'docker' in argv and 'run' in argv:
            launch.append(argv);return subprocess.CompletedProcess(argv,0,'container','')
        if 'docker' in argv and 'inspect' in argv:return subprocess.CompletedProcess(argv,1,'','error: no such object: x')
        if 'docker' in argv and 'exec' in argv:return subprocess.CompletedProcess(argv,0,'writable\n' if mode=='private_warm' else 'readonly\n','')
        if 'rm' in argv and '--one-file-system' in argv:
            import shutil;shutil.rmtree(argv[-1]);return subprocess.CompletedProcess(argv,0,'','')
        return subprocess.CompletedProcess(argv,0,'','')
    def fake_popen(argv,**kwargs):
        if 'archive' in argv:return SimpleNamespace(stdout=None,returncode=0,wait=lambda **kw:0)
        if 'ccache --show-log-stats' in argv[-1]:
            wid=paths[-1]; d=t/'test-run'/('batch-'+mode)/wid/'work/metrics';d.mkdir(parents=True,exist_ok=True)
            for name in ('build-ccache-stats.raw','build-ccache-stats.txt','build-ccache-log-stats.txt'):(d/name).write_text('Hits: 1 / 1')
        return SimpleNamespace(stdout=None,returncode=0,poll=lambda:0,wait=lambda **kw:0)
    m.setattr(a,'run',fake_run);m.setattr(a.subprocess,'Popen',fake_popen)
    for i,role in enumerate(('A','A','B','B')):
        wid=role+str(i%2+1);paths.append(wid)
        result=a.worker(0,(i,1,4096,role,wid),arm,{'batch':'batch-'+mode,'parent_slice':'p','parent_cgroup':str(t),'deadline_monotonic':time.monotonic()+10,'cache_mode':mode,'child_mb':4096,'child_cpus':4,'verify_cache_mount':True,'seed_sha256':a.tree_hash(a.SEED)})
        assert result['exit_code']==0 and result['workspace_removed'] and result['container_absent'],result
    assert len({x[x.index('--name')+1] for x in launch})==4
    for argv in launch:
        assert '--cpus=4' in argv and '--memory=4096m' in argv and '--memory-swap=4096m' in argv
        mount=next(v for v in argv if 'dst=/cache' in v)
        assert mount.endswith(',readonly')==(mode=='shared_readonly')
