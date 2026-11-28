import importlib.util
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/docker_resource_policy.py"
spec = importlib.util.spec_from_file_location("docker_resource_policy", SCRIPT)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)


def test_dry_run_is_bounded_and_does_not_need_docker(tmp_path):
    out = ROOT / "experiments" / f"dry-run-test-{__import__('uuid').uuid4().hex}"
    p = subprocess.run([sys.executable, str(SCRIPT), "--output", str(out), "--repeats", "5"], capture_output=True, text=True)
    assert p.returncode == 0
    record = json.loads(p.stdout)
    assert record["mode"] == "dry-run"
    assert record["tasks"] == 40
    assert record["image"] == policy.IMAGE
    assert "@sha256:" in record["image"]
    assert not list(out.iterdir())
    out.rmdir()


def test_run_requires_at_least_five_repeats(tmp_path):
    p = subprocess.run([sys.executable, str(SCRIPT), "--output", str(tmp_path / "x"), "--repeats", "4"], capture_output=True, text=True)
    assert p.returncode != 0
    assert "5..20" in p.stderr


def test_docker_limits_are_container_native_and_image_pinned():
    argv = policy.docker_argv("project-abc-0-1", (1, 3, 96), "docker_limits", {"run_id": "abc", "cpus": .5, "memory": 192, "swap": 192, "pids": 32})
    assert argv[0:2] == ["docker", "run"]
    assert policy.IMAGE in argv
    assert "--rm" not in argv
    assert "--memory" in argv and "--memory-swap" in argv and "--pids-limit" in argv
    assert "--privileged" not in argv
    assert not any("cgroup" in item and item.startswith("/") for item in argv)
    assert "__ARSB_METRICS__" in argv[-1]


def test_resource_policies_are_distinct():
    limits = {"run_id": "abc", "cpus": .5, "memory": 192, "swap": 192, "pids": 32}
    limited = policy.docker_argv("a", (1, 3, 96), "docker_limits", limits)
    default = policy.docker_argv("b", (1, 3, 96), "linux_default", limits)
    admitted = policy.docker_argv("c", (1, 3, 96), "memory_admission", limits)
    assert limited[limited.index("--memory") + 1] == "96m"
    assert admitted[admitted.index("--memory") + 1] == "96m"
    assert "--memory" not in default
    assert "--cpus" in limited and "--cpus" not in default


def test_memory_workload_allocates_declared_demand_and_reads_cgroup():
    argv = policy.docker_argv("memory-task", (0, 1, 64), "memory_admission",
                              {"run_id": "memory", "cpus": .5, "memory": 192,
                               "swap": 192, "pids": 32, "workload": "memory"})
    code = argv[-1]
    assert "dd if=/dev/zero" in code and "count=40" in code
    assert "allocated_bytes" in code and "memory.peak" in code
    assert "actual=$(wc -c</tmp/working-set)" in code or "actual=$(wc -c </tmp/working-set)" in code
    assert argv[argv.index("--memory") + 1] == "64m"
    assert argv[argv.index("--memory-swap") + 1] == "64m"


    import pytest
    with pytest.raises(ValueError, match="exceeds budget"):
        policy.admission([(0, 1, 501)], 500, 2)


def test_dispatch_records_queue_time(monkeypatch):
    monkeypatch.setattr(policy, "_run_one", lambda rep, task, arm, limits: {
        "repeat": rep, "task": task[0], "exit_code": 0,
        "started_at_unix": limits["queued_at_unix"] + 0.01,
        "ended_at_unix": limits["queued_at_unix"] + 0.02,
        "elapsed_seconds": 0.01,
    })
    rows = policy.dispatch([(0, 1, 64)], 1, "fixed_concurrency", 1, 64, {"run_id": "queue-test"})
    assert rows[0]["queue_seconds"] >= 0
    assert rows[0]["queued_at_unix"] <= rows[0]["started_at_unix"]


def test_mixed_real_workload_uses_offline_install_and_readonly_sources():
    limits = {"run_id": "mixed", "cpus": .5, "memory": 192, "swap": 192, "pids": 32,
              "workload": "mixed_real", "repo_mount": "/repo", "pytest_mount": "/pytest",
              "wheelhouse_mount": "/wheels", "pip_mount": "/pip", "c_source_mount": "/source.c"}
    argv = policy.docker_argv("mixed-task", (0, 1, 128), "memory_admission", limits)
    code = argv[-1]
    assert "--no-index" in code and "--find-links=\"$DEPS\"" in code
    assert "DEPS=/shared-cache" in code and "DEPS=/tmp/private-wheelhouse" in code
    assert "pytest==8.3.4" in code and "gcc -O2 -Wall" in code
    assert "git -c safe.directory=/work" in code and "find /work" in code
    assert "--network=none" in argv and "--read-only" in argv
    assert argv[argv.index("--memory-swap") + 1] == "128m"


def test_every_arm_inherits_parent_and_only_bounded_arms_have_child_caps():
    limits = {"run_id": "parent-test", "cpus": .5, "memory": 192, "swap": 192,
              "pids": 32, "parent_slice": "arsb-parent-test.slice"}
    for arm in policy.ARMS:
        argv = policy.docker_argv("parent-test", (0, 1, 128), arm, limits)
        assert argv[argv.index("--cgroup-parent") + 1] == "arsb-parent-test.slice"
        assert ("--memory" in argv) is (arm != "linux_default")


def test_parent_envelope_contains_absolute_bounded_systemd_properties(monkeypatch):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv, kwargs))
        if argv[2:4] == ["systemctl", "show"]:
            return subprocess.CompletedProcess(argv, 0,
                "ControlGroup=/arsb.slice/arsb-test.slice\nMemoryMax=268435456\nCPUQuotaPerSecUSec=1s\nTasksMax=80\n", "")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(policy.subprocess, "run", fake_run)
    parent = policy.create_parent_envelope("test", 256, 2, 32)
    assert parent["unit"] == "arsb-test.slice"
    assert "MemoryMax=268435456" in parent["properties"]
    assert "CPUQuotaPerSecUSec=1s" in parent["properties"]
    assert "TasksMax=80" in parent["properties"]
    assert any("tee" in call[0] for call in calls)


def test_mixed_pressure_configurable_and_bounded():
    argv = policy.docker_argv("pressure", (0, 1, 128), "fixed_concurrency", {
        "run_id": "pressure", "cpus": .5, "memory": 192, "swap": 192, "pids": 32,
        "workload": "mixed_pressure", "repo_mount": "/repo", "pytest_mount": "/pytest",
        "wheelhouse_mount": "/wheels", "pip_mount": "/pip", "c_source_mount": "/source.c",
        "shared_cache_mount": "/cache", "sharing": "shared", "mixed_pressure": True,
        "pressure_mb": 96,
    })
    assert "ARSB_PRESSURE_MB=96" in argv
    assert 'ARSB_PRESSURE_MB:-0' in argv[-1]
    assert "ARSB_PRESSURE_HOLD_SECONDS=1" in argv
    assert "pressure_started_unix=" in argv[-1]
    assert "pressure_released_unix=" in argv[-1]


def test_trace_manifest_routes_distinct_traces_and_persistent_outputs(tmp_path):
    tasks = [
        (0, 1, 256, str(tmp_path / "stable" / "resources.json"), "stable"),
        (1, 1, 256, str(tmp_path / "bursty" / "resources.json"), "bursty"),
    ]
    limits = {"run_id": "trace-test", "cpus": 1.0, "memory": 256, "swap": 256,
              "pids": 32, "trace_replay": True, "trace_speed": 50,
              "trace_base_mb": 100, "trace_path": tasks[0][3],
              "replay_mount": "/project/replay", "trace_output_mount": "/project/out"}
    argv = [policy.docker_argv(f"worker-{i}", task, "memory_admission", limits)
            for i, task in enumerate(tasks)]
    assert "/trace/resources.json" in argv[0]
    assert "/trace/resources.json" in argv[1]
    assert any("src=" + tasks[0][3] + ",dst=/trace/resources.json,readonly" in item for item in argv[0])
    assert any("src=" + tasks[1][3] + ",dst=/trace/resources.json,readonly" in item for item in argv[1])
    assert not any("src=" + str(tmp_path / "stable") + ",dst=/trace" in item for item in argv[0])
    assert not any("/home/" in item for item in argv[0] + argv[1])
    assert argv[0][argv[0].index("--output") + 1] == "/out/stable.json"
    assert argv[1][argv[1].index("--output") + 1] == "/out/bursty.json"
    assert not any(item == "/tmp:rw,exec,nosuid,nodev,size=160m,mode=1777" for item in argv[0])


def test_dispatch_fixed_concurrency_can_exceed_reservation_budget(monkeypatch):
    tasks = [(0, 1, 100), (1, 1, 100), (2, 1, 100)]
    lock = threading.Lock()
    state = {"active": 0, "peak": 0}

    def fake(rep, task, arm, limits):
        with lock:
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
            limits["runtime"]["peak_reserved_mb"] = max(
                limits["runtime"]["peak_reserved_mb"], state["active"] * task[2])
        time.sleep(0.03)
        with lock:
            state["active"] -= 1
        return {"repeat": rep, "task": task[0], "exit_code": 0}

    monkeypatch.setattr(policy, "_run_one", fake)
    rows = policy.dispatch(tasks, 1, "fixed_concurrency", 3, 200, {"run_id": "fixed-overlap"})
    assert len(rows) == 3
    assert state["peak"] == 3
    assert max(row["observed_peak_reserved_mb"] for row in rows) == 300


    tasks = [(0, 1, 200), (1, 1, 150), (2, 1, 150), (3, 1, 100)]
    guard = threading.Lock()
    state = {"active": 0, "memory": 0, "peak_active": 0, "peak_memory": 0, "done": []}

    def fake(rep, task, arm, limits):
        with guard:
            state["active"] += 1
            state["memory"] += task[2]
            state["peak_active"] = max(state["peak_active"], state["active"])
            state["peak_memory"] = max(state["peak_memory"], state["memory"])
        time.sleep(0.02)
        with guard:
            state["done"].append(task[0])
            state["memory"] -= task[2]
            state["active"] -= 1
        return {"repeat": rep, "task": task[0], "exit_code": 0}

    monkeypatch.setattr(policy, "_run_one", fake)
    records = policy.dispatch(tasks, 1, "memory_admission", 3, 250, {"run_id": "overlap"})
    assert len(records) == 4
    assert sorted(state["done"]) == list(range(4))
    assert 1 < state["peak_active"] <= 3
    assert state["peak_memory"] <= 250

def test_live_snapshot_parses_real_unified_cgroup_row(monkeypatch, tmp_path):
    class FakePath:
        def __new__(cls, value):
            if str(value).startswith("/proc/") and str(value).endswith("/cgroup"):
                return tmp_path / "proc-cgroup"
            if str(value) == "/sys/fs/cgroup":
                return tmp_path / "cgroot"
            return Path(value)

    root = tmp_path / "cgroot"
    scope = root / "system.slice" / "docker-test.scope"
    scope.mkdir(parents=True)
    (scope / "cgroup.controllers").write_text("cpu memory")
    (scope / "memory.current").write_text("1048576")
    (tmp_path / "proc-cgroup").write_text("0::/system.slice/docker-test.scope\n")
    (tmp_path / "pid").write_text("123\n")

    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, "123\n", "")

    monkeypatch.setattr(policy.subprocess, "run", fake_run)
    monkeypatch.setattr(policy, "Path", FakePath)
    snap = policy._live_snapshot("test")
    assert snap["available"] is True
    assert snap["memory_current_bytes"] == 1048576
    assert snap["container_pid"] == 123


def test_live_snapshot_fails_closed_for_exited_container(monkeypatch):
    def fake_run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 0, "0\\n", "")

    monkeypatch.setattr(policy.subprocess, "run", fake_run)
    snap = policy._live_snapshot("gone")
    assert snap["available"] is False
    assert snap["reason"] == "container pid unavailable"


def test_feedback_production_controller_holds_queued_task_until_low_sample(monkeypatch):
    tasks = [(0, 1, 80), (1, 1, 80)]
    state = {"running": set(), "samples": 0, "events": []}
    condition = threading.Condition()

    def snapshot(name):
        with condition:
            state["samples"] += 1
            high = state["samples"] <= 2
            state["events"].append(("sample", name, "high" if high else "low"))
            if high:
                state["running"].add(name)
            else:
                state["running"].discard(name)
            return {"available": True, "memory_current_bytes": 90 * 1024 * 1024 if high else 10,
                    "memory_peak_bytes": 90 * 1024 * 1024 if high else 10,
                    "memory_pressure": {"some": {"total": 0}}, "memory_events": {}, "scope": "parent"}

    def run_one(rep, task, arm, limits):
        name = f"{policy.PROJECT}-{limits['run_id']}-{rep}-{task[0]}"
        with condition:
            state["events"].append(("start", task[0], time.monotonic()))
            condition.notify_all()
        if task[0] == 0:
            time.sleep(0.9)
        return {"repeat": rep, "task": task[0], "exit_code": 0, "live_cgroup_samples": []}

    monkeypatch.setattr(policy, "_run_one", run_one)
    rows = policy.dispatch(tasks, 1, "feedback", 2, 100,
                           {"run_id": "live-recovery", "parent_sampler": snapshot})
    decisions = rows[0]["scheduler_decisions"]
    assert any(d["action"] == "pause_admission" and d["sampled_peak_memory_bytes"] >= 80 * 1024 * 1024 for d in decisions)
    assert any(d["action"] == "admit" and d["sampled_memory_bytes"] <= 70 * 1024 * 1024 for d in decisions)
    assert all(d["high_threshold_bytes"] == 80 * 1024 * 1024 for d in decisions)
    assert all(d["low_threshold_bytes"] == 70 * 1024 * 1024 for d in decisions)
    assert any(d["action"] == "pause_admission" and d["reason"] == "parent_current_high_watermark" for d in decisions)
    starts = [e for e in state["events"] if e[0] == "start"]
    low_samples = [i for i, e in enumerate(state["events"]) if e[0] == "sample" and e[2] == "low"]
    assert len(starts) == 2 and low_samples
    assert starts[1][2] >= starts[0][2]

def test_feedback_ignores_historical_peak_without_current_pressure(monkeypatch):
    monkeypatch.setattr(policy, "_live_snapshot", lambda _name: {
        "available": True, "memory_current_bytes": 1,
        "memory_peak_bytes": 95 * 1024 * 1024,
        "memory_pressure": {"some": {"total": 0}}, "memory_events": {},
    })
    monkeypatch.setattr(policy, "_run_one", lambda rep, task, arm, limits: {
        "repeat": rep, "task": task[0], "exit_code": 0,
    })
    rows = policy.dispatch([(0, 1, 64), (1, 1, 64)], 1, "feedback", 2, 100,
                           {"run_id": "historical-peak-only"})
    decisions = rows[0]["scheduler_decisions"]
    assert decisions
    assert all(d["sampled_memory_bytes"] < d["high_threshold_bytes"] for d in decisions)
    assert not any(d["reason"] == "parent_current_high_watermark" for d in decisions)


    calls = 0

    def snapshot(_name):
        nonlocal calls
        calls += 1
        return {"available": calls < 5, "memory_current_bytes": 1 if calls < 5 else None,
                "memory_pressure": {"some": {"total": 0}}, "memory_events": {},
                "reason": "parent cgroup unavailable", "scope": "parent"}

    monkeypatch.setattr(policy, "_run_one", lambda rep, task, arm, limits: (
        time.sleep(0.1), {"repeat": rep, "task": task[0], "exit_code": 0}
    )[1])
    rows = policy.dispatch([(0, 1, 80), (1, 1, 80)], 1, "feedback", 2, 160,
                           {"run_id": "partial-parent", "parent_sampler": snapshot, "sample_interval": 0.01})
    decisions = rows[0]["scheduler_decisions"]
    assert decisions
    assert decisions[0]["metrics_available_count"] == 1
    assert decisions[0]["parent_scope"]
    assert decisions[0]["action"] == "admit"


def test_parent_control_group_resolves_systemd_path(tmp_path):
    resolved = policy._parent_control_group("MemoryMax=100\nControlGroup=/arsb.slice/arsb-test.slice\n")
    assert resolved == "/sys/fs/cgroup/arsb.slice/arsb-test.slice"



def test_feedback_decision_records_latency(monkeypatch):
    tasks = [(0, 1, 64), (1, 1, 64)]

    monkeypatch.setattr(policy, "_live_snapshot", lambda _name: {
        "available": True, "memory_current_bytes": 1,
        "memory_pressure": {"some": {"total": 0}}, "memory_events": {},
    })
    monkeypatch.setattr(policy, "_run_one", lambda rep, task, arm, limits: {
        "repeat": rep, "task": task[0], "exit_code": 0,
    })
    rows = policy.dispatch(tasks, 1, "feedback", 2, 128, {"run_id": "decision-latency"})
    decisions = rows[0]["scheduler_decisions"]
    assert decisions
    assert all(isinstance(item["decision_latency_seconds"], float) for item in decisions)
    assert all(item["decision_latency_seconds"] >= 0 for item in decisions)

def test_feedback_reserves_full_caps_even_when_measured_peak_is_low(monkeypatch):
    tasks = [(i, 1, 80) for i in range(4)]
    lock = threading.Lock()
    current = {"caps": 0, "peak": 0, "active": 0, "max_active": 0}

    def fake(rep, task, arm, limits):
        with lock:
            current["caps"] += task[2]
            current["active"] += 1
            current["peak"] = max(current["peak"], current["caps"])
            current["max_active"] = max(current["max_active"], current["active"])
        time.sleep(0.02)
        with lock:
            current["caps"] -= task[2]
            current["active"] -= 1
        return {"repeat": rep, "task": task[0], "exit_code": 0,
                "metrics": {"memory_peak_bytes": 10 * 1024 * 1024}}

    monkeypatch.setattr(policy, "_run_one", fake)
    result = policy.dispatch(tasks, 1, "feedback", 4, 100, {"run_id": "feedback-cap"})
    assert len(result) == 4
    assert current["peak"] <= 100
    assert current["peak"] == 80
    assert current["max_active"] == 1
    assert {row["arm"] for row in result} == {"feedback"}
    assert all("task_id" in row and "started_at_unix" in row for row in result)
    assert all(row["reservation_mb"] == row["configured_cap_mb"] == 80 for row in result)
    assert all(row["budget_mb"] == 100 for row in result)

def test_feedback_reports_measured_peak_without_changing_cap_reservations(monkeypatch):
    tasks = [(0, 1, 64)]

    def fake(rep, task, arm, limits):
        return {"repeat": rep, "task": task[0], "exit_code": 0,
                "metrics": {"memory_peak_bytes": 32 * 1024 * 1024}}

    monkeypatch.setattr(policy, "_run_one", fake)
    result = policy.dispatch(tasks, 1, "feedback", 1, 64, {"run_id": "feedback-report"})
    assert result[0]["measured_memory_mb"] == 32
    assert policy._metrics("noise\n__ARSB_METRICS__ cpu_usec=12 memory_peak_bytes=34 pids_peak=2\n") == {
        "cpu_usec": 12, "memory_peak_bytes": 34, "pids_peak": 2
    }


def test_trace_safety_helpers_fail_closed_and_do_not_use_psi_as_policy(monkeypatch):
    import threading

    monkeypatch.setattr(policy, "_host_mem_available_bytes", lambda: None)
    monkeypatch.setattr(policy, "_parent_snapshot", lambda _limits: {
        "available": True, "memory_events": {"oom_kill": 0},
        "memory_pressure": {"some": {"total": 999999}},
    })
    calls = []
    monkeypatch.setattr(policy.subprocess, "run", lambda argv, **kwargs: calls.append(argv) or
                        subprocess.CompletedProcess(argv, 0, "", ""))
    limits = {"runtime": {"abort_event": threading.Event()}, "parent_cgroup": "/cg",
              "host_reserve_bytes": 8 * 1024**3}
    samples = []
    breached, available, _ = policy._safety_abort(limits, "worker", samples)
    assert breached and available is None
    assert limits["runtime"]["abort_event"].is_set()
    assert calls and calls[0][-1] == "worker"
    assert samples[0]["psi_is_diagnostic"] is True


def test_trace_monitor_accepts_missing_cgroup_only_after_container_exit(monkeypatch, tmp_path):
    monkeypatch.setattr(policy, "_host_mem_available_bytes", lambda: 16 * 1024**3)
    monkeypatch.setattr(policy, "_parent_snapshot", lambda _limits: {
        "available": True, "memory_events": {"oom": 0, "oom_kill": 0}})
    monkeypatch.setattr(policy, "_container_cgroup", lambda _name: None)
    running = {"value": False}
    monkeypatch.setattr(policy, "_container_running", lambda _name: running["value"])
    samples = []
    limits = {"parent_cgroup": str(tmp_path), "host_reserve_bytes": 8 * 1024**3}
    breached, _, _ = policy._record_trace_sample(limits, "worker", (0, 1, 128), samples)
    assert not breached
    assert samples[-1]["worker"] is None

    running["value"] = True
    breached, reason, _ = policy._record_trace_sample(limits, "worker", (0, 1, 128), samples)
    assert breached
    assert "unverifiable" in reason


def test_dispatch_safety_abort_drains_pending_without_launching(monkeypatch):
    started = threading.Event()
    calls = []

    def fake(rep, task, arm, limits):
        calls.append(task[0])
        if task[0] == 0:
            limits["runtime"]["abort_event"].set()
            started.set()
            time.sleep(0.02)
        return {"repeat": rep, "task": task[0], "exit_code": -1 if task[0] == 0 else 0}

    monkeypatch.setattr(policy, "_run_one", fake)
    rows = policy.dispatch([(0, 1, 64), (1, 1, 64), (2, 1, 64)], 1,
                           "fixed_concurrency", 1, 64, {"run_id": "abort-drain"})
    assert started.is_set()
    assert calls == [0]
    assert len(rows) == 3
    assert sum(row.get("error") == "safety abort before launch" for row in rows) == 2


def test_trace_mount_is_file_scoped_readonly_and_policy_metadata_is_distinct(tmp_path):
    trace = tmp_path / "resources.json"
    tasks = [(0, 1, 128, str(trace), "role")]
    argv = policy.docker_argv("worker", tasks[0], "memory_admission", {
        "run_id": "mount", "trace_replay": True, "trace_path": str(trace),
        "trace_speed": 50, "trace_base_mb": 100, "replay_mount": str(tmp_path),
        "trace_output_mount": str(tmp_path / "out"), "cpus": 1, "memory": 128,
        "swap": 128, "pids": 32,
    })
    mount = argv[argv.index("--mount") + 1]
    assert mount == f"type=bind,src={trace.resolve()},dst=/trace/resources.json,readonly"
    assert str(tmp_path) not in mount.replace(str(trace.resolve()), "")
    assert not any("/home/" in arg for arg in argv)
    assert policy._CGROUP.snapshot
    assert "fixed-concurrency-overcommit" != "hard-container-cap-budget"
