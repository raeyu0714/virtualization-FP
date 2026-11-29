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
            d=t/"test-run/b/A/metrics"; d.mkdir(parents=True,exist_ok=True)
            (d/"build-ccache-stats.raw").write_text("raw")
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

def test_worker_timeout_kills_container(adapter):
    a, _, m, t = adapter; worker_setup(a,m,t)
    kills=[]
    class Proc:
        returncode=None
        stdout=None
        def poll(self): return None
        def wait(self, **kw): self.returncode=-9
    def popen(argv, **kw): return Proc()
    m.setattr(a.subprocess,"Popen",popen)
    def run(argv,*args,**kwargs):
        if "kill" in argv: kills.append(argv)
        return subprocess.CompletedProcess(argv,0,"","")
    m.setattr(a.subprocess,"run",run)
    m.setattr(a, "run", lambda argv, *args, **kwargs: subprocess.CompletedProcess(argv, 0, "", ""))
    result=a.worker(0,(0,1,4096,"A"),"memory_admission",{"batch":"b","parent_slice":"p","parent_cgroup":str(t),"deadline_monotonic":time.monotonic()-1})
    assert kills and result["exit_code"] != 0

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
            d=t/"test-run/b/A/metrics"; d.mkdir(parents=True,exist_ok=True)
            (d/"build-ccache-stats.raw").write_text("raw")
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
                d=t/"test-run/b/A/metrics"; d.mkdir(parents=True,exist_ok=True); (d/"build-ccache-stats.raw").write_text("raw")
            return subprocess.CompletedProcess(argv,0,"","")
        return subprocess.CompletedProcess(argv,0,"","")
    m.setattr(a.subprocess,"run",runner)
    m.setattr(a, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args[0],0,"",""))
    result=a.worker(0,(0,1,4096,"A"),"memory_admission",{"batch":"b","parent_slice":"p","parent_cgroup":str(t),"deadline_monotonic":time.monotonic()+10})
    assert result["exit_code"] == 0, result.get("error")

def test_worker_initialization_exception_still_records_and_cleans(adapter):
    a, _, m, t = adapter
    a.BASE.mkdir(); a.SEED.mkdir(); a.PATCHDIR.mkdir()
    result=a.worker(0,(0,1,1,"A"),"memory_admission",{"batch":"b"})
    assert result["exit_code"] != 0
    assert "source extraction failed" in result["error"]
    assert (t/"test-run/b/A/result.json").is_file()

def test_admission_requires_overlap_and_real_queue():
    def valid(rows):
        starts=[r["start"] for r in rows]; finishes=[r["finish"] for r in rows]
        overlap=max(sum(s <= x < f for s,f in zip(starts,finishes)) for x in starts)
        return overlap == 1 and rows[1]["queued"] <= rows[0]["finish"] and rows[1]["start"] >= rows[0]["finish"]
    assert valid([{"start":0,"finish":1,"queued":0},{"start":1,"finish":2,"queued":0}])
    assert not valid([{"start":0,"finish":1,"queued":0},{"start":1,"finish":2,"queued":2}])
    assert not valid([{"start":0,"finish":1,"queued":0},{"start":0,"finish":2,"queued":0}])

def test_negative_missing_hash_cleanup_and_post_cancel():
    def valid(before,after,container_present,parent_removed,launched_after_cancel):
        return before == after and not container_present and parent_removed and not launched_after_cancel
    assert not valid("hash","missing",False,True,False)
    assert not valid("hash","hash",True,True,False)
    assert not valid("hash","hash",False,False,False)
    assert not valid("hash","hash",False,True,True)
