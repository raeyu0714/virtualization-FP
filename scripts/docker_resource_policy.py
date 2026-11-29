#!/usr/bin/env python3
"""Docker-native bounded resource policy experiment; never manages host cgroups."""
from __future__ import annotations

import argparse
import concurrent.futures
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_CGROUP_SPEC = importlib.util.spec_from_file_location("arsb_cgroup_metrics", ROOT / "scripts" / "cgroup_metrics.py")
_CGROUP = importlib.util.module_from_spec(_CGROUP_SPEC)
_CGROUP_SPEC.loader.exec_module(_CGROUP)
PROJECT = re.sub(r"[^A-Za-z0-9_.-]", "-", ROOT.name)[:40]
# Immutable local image reference; ``--pull=never`` prevents network changes.
IMAGE = "rust:1.88-bookworm@sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0"
TASKS = [(i, 3 + (i % 3), 64 + (i % 4) * 32) for i in range(8)]
REAL_REPO_TASKS = [(0, 1, 128), (1, 1, 128), (2, 1, 128), (3, 1, 128)]
MIXED_REAL_TASKS = [(0, 1, 128), (1, 1, 128), (2, 1, 128)]
REAL_REPO_TESTS = ("scripts/tests/test_codex_round_boundary.py", "scripts/tests/test_merge_round_traces.py", "scripts/tests/test_codex_prompt_0147.py")
MIXED_TESTS = ("scripts/tests/test_codex_round_boundary.py", "scripts/tests/test_merge_round_traces.py")
MIXED_PRESSURE_TASKS = [(0, 1, 128), (1, 1, 128), (2, 1, 128), (3, 1, 128)]
MIXED_IMAGE_PIP = "/opt/cv-shared/lib/python3.12/site-packages/pip"
MIXED_WHEELHOUSE = "/workspace/projects/agent-resource-sandbox/.goal/e4-independent-v1/artifacts/20261126T174707Z-637462/wheels"
MIXED_C_SOURCE = "tools/third_party/agentcgroup/agentcg/scheduler/eval/workload/latency_test.c"
ARMS = ("docker_limits", "static_quota", "memory_admission", "fixed_concurrency", "feedback", "adaptive_feedback", "linux_default")


def _systemctl(*args, input_text=None, timeout=20):
    return subprocess.run(["sudo", "-n", "systemctl", *args], input=input_text,
                          stdin=subprocess.DEVNULL if input_text is None else None,
                          capture_output=True, text=True, timeout=timeout, check=False)


def create_parent_envelope(run_id, budget_mb, concurrency, pids_per_container, cpu_quota_percent=None):
    """Create a project-owned transient systemd slice for every Docker arm."""
    unit = f"arsb-{run_id}.slice"
    unit_path = Path("/run/systemd/system") / unit
    tasks_max = max(64, concurrency * pids_per_container + 16)
    memory_max = budget_mb * 1024 * 1024
    cpu_quota_percent = max(1, concurrency * 50) if cpu_quota_percent is None else cpu_quota_percent
    if cpu_quota_percent <= 0:
        raise ValueError("CPU quota must be positive")
    cpu_quota_usec = cpu_quota_percent * 10000
    content = ("[Unit]\nDescription=ARSB bounded experiment envelope\n\n[Slice]\n"
               f"MemoryMax={memory_max}\nMemorySwapMax=0\nCPUQuota={cpu_quota_percent}%\n"
               f"TasksMax={tasks_max}\n")
    installed = subprocess.run(["sudo", "-n", "tee", str(unit_path)], input=content,
                               capture_output=True, text=True, timeout=20, check=False)
    if installed.returncode:
        raise RuntimeError(f"install parent slice failed: {installed.stderr.strip()}")
    chmod = subprocess.run(["sudo", "-n", "chmod", "0644", str(unit_path)],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20, check=False)
    if chmod.returncode:
        raise RuntimeError(f"chmod parent slice failed: {chmod.stderr.strip()}")
    reload_result = _systemctl("daemon-reload")
    if reload_result.returncode:
        raise RuntimeError(f"systemd daemon-reload failed: {reload_result.stderr.strip()}")
    started = _systemctl("start", unit)
    if started.returncode:
        raise RuntimeError(f"start parent slice failed: {started.stderr.strip()}")
    show = _systemctl("show", unit, "--property=ControlGroup,MemoryMax,MemorySwapMax,CPUQuotaPerSecUSec,TasksMax", "--no-pager")
    if show.returncode:
        raise RuntimeError(f"inspect parent slice failed: {show.stderr.strip()}")
    return {"unit": unit, "unit_path": str(unit_path), "properties": show.stdout}


def remove_parent_envelope(parent):
    if not parent:
        return
    unit = parent["unit"]
    _systemctl("stop", unit)
    removed = subprocess.run(["sudo", "-n", "rm", "-f", parent["unit_path"]],
                             stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20, check=False)
    _systemctl("daemon-reload")
    if removed.returncode:
        raise RuntimeError(f"remove parent slice failed: {removed.stderr.strip()}")


def admission(tasks, budget, concurrency):
    """Validate scheduler inputs and retain tasks in deterministic order."""
    if budget <= 0 or concurrency <= 0:
        raise ValueError("budget and concurrency must be positive")
    result = list(tasks)
    if any(len(task) < 3 or task[2] <= 0 for task in result):
        raise ValueError("tasks must have at least (id, seconds, memory) and positive memory requests")
    oversized = [task[0] for task in result if task[2] > budget]
    if oversized:
        raise ValueError(f"task memory request exceeds budget: {oversized}")
    return result


def docker_argv(name, task, arm, limits):
    _, seconds, memory = task[:3]
    if limits.get("trace_replay"):
        trace = task[3] if len(task) > 3 else limits["trace_path"]
        role = task[4] if len(task) > 4 else limits.get("trace_role", "trace")
        output_name = f"{role}.json"
        cmd = ["python3", "-I", "/replay/trace_replay.py", f"/trace/{Path(trace).name}",
               "--speed", str(limits["trace_speed"]), "--base-memory-mb", str(limits["trace_base_mb"]),
               "--name", role, "--output", f"/out/{output_name}"]
    elif limits.get("workload", "cpu") in {"real_repo", "mixed_real", "mixed_pressure"}:
        code = ('DEPS=/shared-cache; test -d "$DEPS" || DEPS=/wheelhouse; '
                'PRIVATE_DEPS=/tmp/private-wheelhouse; mkdir -p "$PRIVATE_DEPS"; '
                'python3 -m pip install --no-index --find-links="$DEPS" pytest==8.3.4; '
                'gcc -O2 -Wall /agentcgroup/agentcg/scheduler/eval/workload/latency_test.c -o /tmp/latency_test; '
                'git -c safe.directory=/work -C /work status --short >/dev/null; '
                'find /work -maxdepth 2 -type f | head -n 1 >/dev/null; '
                'if [ "${ARSB_PRESSURE_MB:-0}" -gt 0 ]; then '
                'pressure_started_unix=$(date +%s.%N); '
                'dd if=/dev/zero of=/tmp/pressure bs=1048576 count="$ARSB_PRESSURE_MB" status=none; '
                'sleep "${ARSB_PRESSURE_HOLD_SECONDS:-1}"; rm -f /tmp/pressure; '
                'pressure_released_unix=$(date +%s.%N); fi; '
                'printf "__ARSB_METRICS__ cpu_usec=%s memory_peak_bytes=%s pids_peak=%s\\n" '
                '"$(cat /sys/fs/cgroup/cpu.stat 2>/dev/null | awk \'$1=="usage_usec"{print $2; exit}\')" '
                '"$(cat /sys/fs/cgroup/memory.peak 2>/dev/null || printf 0)" '
                '"$(cat /sys/fs/cgroup/pids.peak 2>/dev/null || printf 0)"')
        cmd = ["sh", "-c", code]
    elif limits.get("workload", "cpu") == "memory":
        amount = max(1, memory - 24)
        code = (f"dd if=/dev/zero of=/tmp/working-set bs=1048576 count={amount} status=none && "
                "actual=$(wc -c </tmp/working-set) && "
                "printf '__ARSB_METRICS__ allocated_bytes=%s cpu_usec=%s memory_current_bytes=%s memory_peak_bytes=%s pids_peak=%s\\n' \"$actual\" "
                "$(cat /sys/fs/cgroup/cpu.stat 2>/dev/null | awk '$1==\"usage_usec\"{print $2; exit}') "
                "$(cat /sys/fs/cgroup/memory.current 2>/dev/null || printf 0) "
                "$(cat /sys/fs/cgroup/memory.peak 2>/dev/null || printf 0) "
                "$(cat /sys/fs/cgroup/pids.peak 2>/dev/null || printf 0)")
        cmd = ["sh", "-c", code]
    else:
        code = ("end=$(($(date +%s)+" + str(seconds) + ")); x=0; "
                "while [ $(date +%s) -lt $end ]; do x=$((x+1)); done; "
                "printf '__ARSB_METRICS__ cpu_usec=%s memory_peak_bytes=%s pids_peak=%s iterations=%s\\n' "
                "$(cat /sys/fs/cgroup/cpu.stat 2>/dev/null | awk '$1==\"usage_usec\"{print $2; exit}') "
                "$(cat /sys/fs/cgroup/memory.peak 2>/dev/null || printf 0) "
                "$(cat /sys/fs/cgroup/pids.peak 2>/dev/null || printf 0) $x")
        cmd = ["sh", "-c", code]
    args = ["docker", "run", "--pull=never", "--name", name,
            "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--user", "65534:65534"]
    if limits.get("parent_slice"):
        args += ["--cgroup-parent", limits["parent_slice"]]
    if limits.get("trace_replay"):
        trace_file = Path(task[3] if len(task) > 3 else limits["trace_path"]).resolve()
        role = task[4] if len(task) > 4 else limits.get("trace_role", "trace")
        args += ["--mount", f"type=bind,src={trace_file},dst=/trace/{trace_file.name},readonly",
                 "--mount", f"type=bind,src={limits['replay_mount']},dst=/replay,readonly",
                 "--mount", f"type=bind,src={limits['trace_output_mount']},dst=/out"]
    elif limits.get("workload") in {"real_repo", "mixed_real", "mixed_pressure"}:
        args += ["--mount", f"type=bind,src={limits['repo_mount']},dst=/work,readonly",
                 "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=160m,mode=1777",
                 "--mount", f"type=bind,src={limits['pytest_mount']},dst=/opt/pytest,readonly"]
        if limits.get("workload") in {"mixed_real", "mixed_pressure"}:
            if limits.get("mixed_pressure"):
                args += ["-e", f"ARSB_PRESSURE_MB={limits.get('pressure_mb', 40)}", "-e", f"ARSB_PRESSURE_HOLD_SECONDS={limits.get('pressure_hold_seconds', 1)}"]
            args += ["--mount", f"type=bind,src={limits['wheelhouse_mount']},dst=/wheelhouse,readonly",
                     "--mount", f"type=bind,src={limits['pip_mount']},dst=/bootstrap/pip,readonly",
                     "--mount", f"type=bind,src={limits['c_source_mount']},dst=/agentcgroup/agentcg/scheduler/eval/workload/latency_test.c,readonly"]
            if limits.get("sharing") == "shared":
                args += ["--mount", f"type=bind,src={limits['shared_cache_mount']},dst=/shared-cache,readonly"]
    if limits.get("workload") == "memory":
        args += ["--tmpfs", f"/tmp:rw,noexec,nosuid,size={max(1, memory - 24)}m"]
    if arm != "linux_default":
        args += ["--memory", f"{memory}m", "--memory-swap", f"{memory}m",
                 "--cpus", str(limits["cpus"]), "--pids-limit", str(limits["pids"])]
    return args + [IMAGE, *cmd]

def _metrics(stdout):
    result = {}
    for line in stdout.splitlines():
        if line.startswith("__ARSB_METRICS__ "):
            for item in line.split()[1:]:
                key, _, value = item.partition("=")
                try:
                    result[key] = int(value)
                except ValueError:
                    pass
    return result


def _live_snapshot(name):
    inspected = subprocess.run(
        ["sudo", "-n", "docker", "inspect", "--format", "{{.State.Pid}}", name],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False)
    if inspected.returncode or not inspected.stdout.strip().isdigit():
        return {"available": False, "reason": "container pid unavailable", "inspect_error": inspected.stderr[-1000:]}
    pid = int(inspected.stdout.strip())
    try:
        rows = [line.split(":", 2) for line in Path(f"/proc/{pid}/cgroup").read_text().splitlines()]
        rel = next(row[2].lstrip("/") for row in rows if len(row) == 3 and row[0] == "0" and row[1] == "")
        candidates = [Path("/sys/fs/cgroup").resolve(strict=True),
                      Path("/sys/fs/cgroup/system.slice/docker-" + name + ".scope")]
        mount = candidates[0]
        scopes = []
        for candidate in (mount / rel, *candidates[1:]):
            try:
                scope = candidate.resolve(strict=True)
            except OSError:
                continue
            if scope == mount or mount in scope.parents:
                scopes.append(scope)
        if not scopes:
            raise FileNotFoundError(f"container cgroup not found for {name}: {rel}")
        scope = scopes[0]
        snap = _CGROUP.snapshot(scope)
        snap["available"] = True
        snap["container_pid"] = pid
        return snap
    except (OSError, ValueError, StopIteration) as exc:
        return {"available": False, "container_pid": pid, "reason": str(exc)}


def _sample_live(name, limits):
    """Sample through the production path; injectable for controller integration tests."""
    sampler = limits.get("live_sampler")
    return sampler(name) if sampler is not None else _live_snapshot(name)


def _parent_snapshot(limits):
    """Read the common parent cgroup, or use an injected integration sampler."""
    sampler = limits.get("parent_sampler")
    if sampler is not None:
        return sampler(limits.get("parent_cgroup", "parent"))
    path = limits.get("parent_cgroup")
    if not path:
        return {"available": False, "reason": "parent cgroup unavailable"}
    try:
        snap = _CGROUP.snapshot(Path(path))
        snap["available"] = True
        snap["scope"] = "parent"
        return snap
    except (OSError, ValueError) as exc:
        return {"available": False, "reason": str(exc), "scope": "parent"}


def _parent_control_group(properties):
    """Resolve systemd's ControlGroup property into the host cgroup tree."""
    for line in properties.splitlines():
        key, _, value = line.partition("=")
        if key == "ControlGroup" and value:
            candidate = Path("/sys/fs/cgroup") / value.lstrip("/")
            try:
                return str(candidate.resolve(strict=True))
            except OSError:
                return str(candidate)
    return None


def _wait_live_snapshot(name, timeout=0.5, interval=0.05, sampler=None, limits=None):
    """Retry startup races, but never treat an unavailable sample as usable."""
    deadline = time.monotonic() + timeout
    last = {"available": False, "reason": "container pid unavailable"}
    sample_limits = dict(limits or {})
    if sampler is not None:
        sample_limits["live_sampler"] = sampler
    while True:
        last = _sample_live(name, sample_limits)
        if last.get("available") or time.monotonic() >= deadline:
            return last
        time.sleep(interval)


def _host_mem_available_bytes():
    try:
        values = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines() if ":" in line)
        return int(values["MemAvailable"].split()[0]) * 1024
    except (OSError, KeyError, ValueError):
        return None


def _container_running(name):
    state = subprocess.run(["sudo", "-n", "docker", "inspect", "--format", "{{.State.Running}}", name],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False)
    return state.returncode == 0 and state.stdout.strip() == "true"


def _record_trace_sample(limits, name, task, trace_samples):
    available = _host_mem_available_bytes()
    parent_sample = _parent_snapshot(limits)
    child = _container_cgroup(name)
    # Docker's PID/cgroup becomes visible just after `run -d`; tolerate only
    # that bounded startup race, while still failing closed for a live worker.
    if child is None and _container_running(name):
        deadline = time.monotonic() + limits.get("cgroup_startup_timeout", 0.5)
        while child is None and time.monotonic() < deadline:
            time.sleep(0.05)
            child = _container_cgroup(name)
    child_sample = None
    verification = None
    if child is not None:
        try:
            child_sample = _CGROUP.snapshot(child)
            child_sample["cpu_max"] = (child / "cpu.max").read_text().strip()
            if limits.get("parent_cgroup"):
                verification = _verify_container_limits(name, Path(limits["parent_cgroup"]), task[2])
        except (OSError, ValueError):
            pass
    sample = {"sampled_at_unix": time.time(), "host_mem_available_bytes": available,
              "parent": parent_sample, "worker": child_sample,
              "container_limits": verification, "psi_is_diagnostic": True}
    trace_samples.append(sample)
    reserve = limits.get("host_reserve_bytes", 8 * 1024**3)
    if available is None or available < reserve:
        return True, "host MemAvailable unavailable or below reserve", available
    expected_parent = limits.get("expected_parent_limits")
    if limits.get("parent_cgroup") and not parent_sample.get("available"):
        return True, f"parent cgroup snapshot unavailable: {parent_sample.get('reason')}", available
    if expected_parent:
        actual_parent = {key: parent_sample.get(key) for key in expected_parent}
        if actual_parent != expected_parent:
            return True, f"parent cgroup limits mismatch: expected={expected_parent}, actual={actual_parent}", available
    if parent_sample.get("available") and (
            parent_sample.get("memory_events", {}).get("oom", 0) > 0 or
            parent_sample.get("memory_events", {}).get("oom_kill", 0) > 0):
        return True, "parent cgroup OOM event", available
    if _container_running(name) and (child is None or (limits.get("parent_cgroup") and
                         (verification is None or not verification.get("verified")))):
        return True, f"worker cgroup ancestry/limits unverifiable: {verification}", available
    return False, None, available


def _container_cgroup(name):
    inspected = subprocess.run(["sudo", "-n", "docker", "inspect", "--format", "{{.State.Pid}}", name],
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False)
    if inspected.returncode or not inspected.stdout.strip().isdigit():
        return None
    try:
        rows = Path(f"/proc/{inspected.stdout.strip()}/cgroup").read_text().splitlines()
        relative = next(row.split(":", 2)[2].lstrip("/") for row in rows if row.startswith("0::"))
        path = (Path("/sys/fs/cgroup") / relative).resolve(strict=True)
        root = Path("/sys/fs/cgroup").resolve(strict=True)
        return path if path != root and root in path.parents else None
    except (OSError, StopIteration):
        return None


def _verify_container_limits(name, parent, memory_mb, cpus="100000 100000", pids="32"):
    child = _container_cgroup(name)
    if child is None or parent not in child.parents:
        return {"verified": False, "reason": "container cgroup escaped or unavailable", "cgroup": str(child) if child else None}
    try:
        snapshot = _CGROUP.snapshot(child)
        snapshot["cpu_max"] = (child / "cpu.max").read_text().strip()
    except (OSError, ValueError) as exc:
        return {"verified": False, "reason": str(exc), "cgroup": str(child)}
    expected = {"memory_max_bytes": memory_mb * 1024 * 1024,
                "memory_swap_max_bytes": 0, "cpu_max": cpus, "pids_max": int(pids)}
    actual = {key: snapshot.get(key) for key in expected}
    ok = actual == expected
    return {"verified": ok, "cgroup": str(child), "expected": expected, "actual": actual}


def _safety_abort(limits, name, trace_samples):
    runtime = limits.get("runtime", {})
    available = _host_mem_available_bytes()
    reserve = limits.get("host_reserve_bytes", 8 * 1024**3)
    breach = available is None or available < reserve
    trace_samples.append({"sampled_at_unix": time.time(), "host_mem_available_bytes": available,
                          "psi_is_diagnostic": True})
    if breach:
        runtime.setdefault("abort_event", threading.Event()).set()
        subprocess.run(["sudo", "-n", "docker", "kill", name], stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=5, check=False)
    return breach, available, {}


def _run_one(rep, task, arm, limits):
    worker = limits.get("worker_runner")
    if worker is not None:
        return worker(rep, task, arm, limits)
    name = f"{PROJECT}-{limits['run_id']}-{rep}-{task[0]}"
    gate = Path(limits["gate"]) if limits.get("gate") else None
    cmd = docker_argv(name, task, arm, limits)
    start = time.monotonic()
    started_at = time.time()
    runtime = limits.get("runtime")
    if runtime is not None:
        with runtime["lock"]:
            if runtime["abort_event"].is_set():
                return {"run_id": limits["run_id"], "arm": arm, "repeat": rep, "task": task[0],
                        "task_id": f"r{rep}-t{task[0]}", "memory_request_mb": task[2],
                        "reservation_mb": task[2], "exit_code": -1, "error": "safety abort before launch",
                        "started_at_unix": time.time(), "ended_at_unix": time.time(), "queue_seconds": 0.0,
                        "elapsed_seconds": 0.0, "trace_cgroup_samples": []}
            runtime["active"] += 1
            runtime["reserved_mb"] += task[2]
            runtime["peak_active"] = max(runtime["peak_active"], runtime["active"])
            runtime["peak_reserved_mb"] = max(runtime["peak_reserved_mb"], runtime["reserved_mb"])
            active_count = runtime["active"]
            active_reserved_mb = runtime["reserved_mb"]
    else:
        active_count = active_reserved_mb = None
    run = inspect = cleanup = None
    error = None
    live_samples = []
    trace_samples = []
    sampler_stop = threading.Event()
    sampler = None
    if limits.get("live_feedback"):
        def sample_loop():
            while not sampler_stop.is_set():
                live_samples.append({"sampled_at_unix": time.time(), **_sample_live(name, limits)})
                sampler_stop.wait(limits.get("sample_interval", 0.25))
        sampler = threading.Thread(target=sample_loop, daemon=True)
        sampler.start()
    try:
        docker_cmd = ["sudo", "-n", *cmd]
        if limits.get("live_feedback"):
            image_index = cmd.index(IMAGE)
            docker_cmd = ["sudo", "-n", "docker", "run", *cmd[2:image_index], "-d", IMAGE, *cmd[image_index + 1:]]
            launched = subprocess.run(docker_cmd, stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, timeout=10, check=False)
            if launched.returncode:
                run = launched
            else:
                deadline = time.monotonic() + limits.get("task_timeout", 45)
                while time.monotonic() < deadline:
                    sample = {"sampled_at_unix": time.time(), **_sample_live(name, limits)}
                    live_samples.append(sample)
                    state = subprocess.run(["sudo", "-n", "docker", "inspect", "--format", "{{.State.Running}}", name],
                                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False)
                    if state.returncode or state.stdout.strip() != "true":
                        break
                    time.sleep(limits.get("sample_interval", 0.25))
                else:
                    subprocess.run(["sudo", "-n", "docker", "kill", name], stdin=subprocess.DEVNULL,
                                   capture_output=True, text=True, timeout=5, check=False)
                    error = "container exceeded task timeout"
                wait = subprocess.run(["sudo", "-n", "docker", "wait", name], stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, timeout=10, check=False)
                logs = subprocess.run(["sudo", "-n", "docker", "logs", name], stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, timeout=10, check=False)
                run = subprocess.CompletedProcess(docker_cmd, int(wait.stdout.strip()) if wait.returncode == 0 and wait.stdout.strip().isdigit() else -1,
                                                  logs.stdout, logs.stderr)
        else:
            if limits.get("trace_replay"):
                image_index = cmd.index(IMAGE)
                docker_cmd = ["sudo", "-n", "docker", "run", *cmd[2:image_index], "-d", IMAGE, *cmd[image_index + 1:]]
                launched = subprocess.run(docker_cmd, stdin=subprocess.DEVNULL,
                                          capture_output=True, text=True, timeout=10, check=False)
                if launched.returncode:
                    run = launched
                else:
                    deadline = time.monotonic() + limits.get("task_timeout", 120)
                    trace_dir = Path(limits["trace_output_mount"])
                    while time.monotonic() < deadline:
                        breached, breach_reason, available = _record_trace_sample(limits, name, task, trace_samples)
                        if breached:
                            runtime["abort_event"].set()
                            subprocess.run(["sudo", "-n", "docker", "kill", name], stdin=subprocess.DEVNULL,
                                           capture_output=True, text=True, timeout=5, check=False)
                            error = f"safety abort: {breach_reason}; host_mem_available={available}"
                            break
                        state = subprocess.run(["sudo", "-n", "docker", "inspect", "--format", "{{.State.Running}}", name],
                                               stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False)
                        if state.returncode or state.stdout.strip() != "true":
                            break
                        time.sleep(limits.get("sample_interval", 0.05))
                    else:
                        subprocess.run(["sudo", "-n", "docker", "kill", name], stdin=subprocess.DEVNULL,
                                       capture_output=True, text=True, timeout=5, check=False)
                        error = "trace container exceeded task timeout"
                    wait = subprocess.run(["sudo", "-n", "docker", "wait", name], stdin=subprocess.DEVNULL,
                                          capture_output=True, text=True, timeout=10, check=False)
                    logs = subprocess.run(["sudo", "-n", "docker", "logs", name], stdin=subprocess.DEVNULL,
                                          capture_output=True, text=True, timeout=10, check=False)
                    if limits.get("trace_replay"):
                        trace = task[3] if len(task) > 3 else limits["trace_path"]
                        role = task[4] if len(task) > 4 else limits.get("trace_role", "trace")
                        destination = Path(limits["trace_output_mount"]) / f"{role}.json"
                        output_file = destination.resolve()
                        if not output_file.is_file() or output_file.stat().st_size == 0:
                            error = f"replay output missing or empty: {output_file}"
                    run = subprocess.CompletedProcess(docker_cmd, int(wait.stdout.strip()) if wait.returncode == 0 and wait.stdout.strip().isdigit() else -1,
                                                      logs.stdout, logs.stderr)
            else:
                run = subprocess.run(docker_cmd, stdin=subprocess.DEVNULL,
                                     capture_output=True, text=True, timeout=limits.get("task_timeout", 45), check=False)
        if gate is not None:
            gate.write_text("go\\n")
        inspect = subprocess.run(
            ["sudo", "-n", "docker", "inspect", "--format",
             "{{json .HostConfig}} {{json .State}}", name],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False)
    except (subprocess.TimeoutExpired, OSError) as exc:
        error = str(exc)
    finally:
        sampler_stop.set()
        if sampler is not None:
            sampler.join(timeout=2)
        try:
            cleanup = subprocess.run(["sudo", "-n", "docker", "rm", "-f", name],
                                     stdin=subprocess.DEVNULL, capture_output=True,
                                     text=True, timeout=10, check=False)
        except (subprocess.TimeoutExpired, OSError) as exc:
            error = f"{error}; cleanup: {exc}" if error else f"cleanup: {exc}"
        finally:
            if gate is not None:
                gate.unlink(missing_ok=True)
            if runtime is not None:
                with runtime["lock"]:
                    runtime["active"] -= 1
                    runtime["reserved_mb"] -= task[2]
                    active_count_at_end = runtime["active"]
                    active_reserved_mb_at_end = runtime["reserved_mb"]
            else:
                active_count_at_end = active_reserved_mb_at_end = None
    metrics = _metrics(run.stdout) if run is not None else {}
    ended_at = time.time()
    return {"run_id": limits["run_id"], "arm": arm, "repeat": rep, "task": task[0],
            "task_id": f"r{rep}-t{task[0]}", "memory_request_mb": task[2],
            "configured_cap_mb": task[2] if arm != "linux_default" else None,
            "configured_swap_mb": task[2] if arm != "linux_default" else None,
            "parent_cgroup": limits.get("parent_cgroup"),
            "reservation_semantics": "fixed-concurrency-overcommit" if arm == "fixed_concurrency" else "hard-container-cap-budget",
            "host_reserve_bytes": limits.get("host_reserve_bytes"),
            "limits": {"memory_mb": task[2] if arm != "linux_default" else None,
                       "swap_mb": task[2] if arm != "linux_default" else None,
                       "cpus": limits["cpus"] if arm != "linux_default" else None,
                       "pids": limits["pids"] if arm != "linux_default" else None,
                       "timeout_seconds": limits.get("task_timeout", 45)},
            "active_count_at_start": active_count, "active_reserved_mb_at_start": active_reserved_mb,
            "active_count_at_end": active_count_at_end,
            "active_reserved_mb_at_end": active_reserved_mb_at_end,
            "started_at_unix": started_at, "ended_at_unix": ended_at,
            "queued_at_unix": limits.get("queued_at_unix", started_at),
            "queue_seconds": max(0.0, started_at - limits.get("queued_at_unix", started_at)),
            "start_monotonic": start, "elapsed_seconds": time.monotonic() - start,
            "argv": cmd, "exit_code": run.returncode if run is not None else -1,
            "stdout": run.stdout if run is not None else "",
            "stderr": run.stderr if run is not None else "", "error": error,
            "metrics": metrics,
            "live_cgroup_samples": live_samples,
            "trace_cgroup_samples": trace_samples,
            "inspect": inspect.stdout if inspect is not None else "",
            "inspect_exit": inspect.returncode if inspect is not None else -1,
            "inspect_error": inspect.stderr if inspect is not None else "",
            "cleanup_exit": cleanup.returncode if cleanup is not None else -1,
            "cleanup_error": cleanup.stderr if cleanup is not None else ""}


def dispatch(tasks, repeats, arm, concurrency, budget, limits):
    """Run all tasks with explicit reservations and bounded overlap."""
    if concurrency <= 0 or budget <= 0:
        raise ValueError("concurrency and budget must be positive")
    # docker_limits is a serial enforcement reference; fixed_concurrency uses
    # the caller's worker cap, while admission/feedback also enforce reservations.
    policy_concurrency = (1 if arm == "docker_limits" else
                          limits.get("static_concurrency", concurrency) if arm == "static_quota" else concurrency)
    pending = [(rep, task) for rep in range(repeats) for task in tasks]
    pending_since = {(rep, task[0]): time.time() for rep, task in pending}
    records = []
    active = {}
    active_memory = 0
    observed = {}
    runtime = {"lock": threading.Lock(), "active": 0, "reserved_mb": 0,
               "peak_active": 0, "peak_reserved_mb": 0, "decisions": [],
               "feedback_paused": False, "last_feedback_unix": 0.0,
               "parent_current_high_seen": False, "abort_event": limits.get("abort_event") or threading.Event()}
    limits = dict(limits, budget_mb=budget, runtime=runtime,
                  live_feedback=(arm in {"feedback", "adaptive_feedback"}), sample_interval=0.25,
                  host_reserve_bytes=limits.get("host_reserve_bytes", 8 * 1024**3))
    aborted = False
    abort_reason = None
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=policy_concurrency)
    try:
        while pending or active:
            if runtime["abort_event"].is_set() and not aborted:
                aborted = True
                pending.sort(key=lambda item: (item[0], item[1][0]))
                abort_reason = "safety abort before launch"
                for rep, task in pending:
                    records.append({"run_id": limits["run_id"], "arm": arm, "repeat": rep,
                                    "task": task[0], "task_id": f"r{rep}-t{task[0]}",
                                    "memory_request_mb": task[2], "reservation_mb": task[2],
                                    "exit_code": -1, "error": abort_reason,
                                    "started_at_unix": time.time(), "ended_at_unix": time.time(),
                                    "queue_seconds": max(0.0, time.time() - pending_since[(rep, task[0])]),
                                    "elapsed_seconds": 0.0, "trace_cgroup_samples": []})
                pending.clear()
            launched = True
            while pending and len(active) < policy_concurrency and launched:
                launched = False
                feedback_inputs = []
                if arm in {"feedback", "adaptive_feedback"} and active:
                    decision_started_monotonic = time.monotonic()
                    parent_sample = _parent_snapshot(limits)
                    feedback_inputs.append(parent_sample)
                    usable = [parent_sample] if parent_sample.get("available") else []
                    used = parent_sample.get("memory_current_bytes") or 0
                    observed_peak = parent_sample.get("memory_peak_bytes") or 0
                    decision_memory = max(used, observed_peak)
                    pressure = sum((parent_sample.get("memory_pressure", {}).get("some", {}).get("total", 0) or 0)
                                  for _ in usable)
                    recent_oom = bool(usable) and (
                        parent_sample.get("memory_events", {}).get("oom", 0) > 0 or
                        parent_sample.get("memory_events", {}).get("oom_kill", 0) > 0)
                    unavailable = not usable
                    high_fraction, low_fraction = (limits.get("feedback_high_fraction", 0.80),
                                                   limits.get("feedback_low_fraction", 0.70))
                    high = budget * 1024 * 1024 * high_fraction
                    low = budget * 1024 * 1024 * low_fraction
                    cooldown = 0.5 if arm == "adaptive_feedback" else 1.0
                    previous = runtime["feedback_paused"]
                    high_seen_before = runtime["parent_current_high_seen"]
                    if unavailable:
                        runtime["feedback_paused"] = True
                        reason = "metrics_unavailable_fail_closed"
                    elif previous and high_seen_before and used <= low:
                        runtime["feedback_paused"] = False
                        runtime["last_feedback_unix"] = time.time()
                        reason = "below_low_watermark_after_high"
                    elif recent_oom or used >= high:
                        runtime["feedback_paused"] = True
                        if used >= high:
                            runtime["parent_current_high_seen"] = True
                        reason = "memory_pressure_or_oom" if recent_oom else "parent_current_high_watermark"
                    elif used <= low and not runtime["parent_current_high_seen"] and time.time() - runtime["last_feedback_unix"] >= cooldown:
                        runtime["feedback_paused"] = False
                        runtime["last_feedback_unix"] = time.time()
                        reason = "below_low_watermark_after_cooldown"
                    else:
                        reason = "hysteresis_hold"
                    decision = {"at_unix": time.time(), "action": "pause_admission" if runtime["feedback_paused"] else "admit",
                                "decision_latency_seconds": time.monotonic() - decision_started_monotonic,
                                "reason": reason, "reserved_memory_mb": active_memory, "budget_mb": budget,
                                "high_threshold_bytes": high, "low_threshold_bytes": low,
                                "sampled_memory_bytes": used, "sampled_peak_memory_bytes": observed_peak,
                                "decision_memory_bytes": decision_memory, "memory_pressure_total": pressure,
                                "metrics_available_count": len(usable), "active_samples": feedback_inputs,
                                "parent_scope": bool(parent_sample.get("scope") == "parent"),
                                "pending_tasks": len(pending), "active_tasks": len(active),
                                "paused_before": previous}
                    runtime["decisions"].append(decision)
                    if runtime["feedback_paused"]:
                        launched = False
                        break
                    if len(active) >= policy_concurrency:
                        launched = False
                        break
                for pos, (rep, task) in enumerate(pending):
                    if runtime["abort_event"].is_set():
                        launched = False
                        break
                    declared = task[2]
                    # Hard-budget mode reserves the full Docker memory cap.  Feedback
                    # measurements are diagnostic only: using a smaller observed peak
                    # could admit overlapping containers whose configured caps exceed
                    # the budget (the failure captured in feedback-cap-invariant-v1).
                    need = declared
                    if runtime["abort_event"].is_set():
                        launched = False
                        break
                    if arm == "fixed_concurrency" or not active or active_memory + need <= budget:
                        pending.pop(pos)
                        task_limits = dict(limits)
                        task_limits.pop("gate", None)
                        task_limits.pop("runtime", None)
                        task_limits["runtime"] = runtime
                        task_limits["queued_at_unix"] = pending_since[(rep, task[0])]
                        task_limits["pending_tasks_at_dispatch"] = len(pending) - 1
                        if limits.get("workload") == "mixed_pressure":
                            task_limits["pressure"] = True
                        if limits.get("workload") in {"mixed_real", "mixed_pressure"}:
                            task_limits["sharing"] = limits.get("sharing", "shared")
                        if limits.get("workload") == "memory":
                            gate = ROOT / "experiments" / f".gate-{limits['run_id']}-{rep}-{task[0]}"
                            gate.parent.mkdir(exist_ok=True)
                            gate.touch(mode=0o644, exist_ok=False)
                            gate.chmod(0o644)
                            task_limits["gate"] = str(gate)
                        future = pool.submit(_run_one, rep, task, arm, task_limits)
                        active[future] = (need, rep, task)
                        active_memory += need
                        launched = True
                        break
            if pending and runtime["abort_event"].is_set():
                # Re-enter the outer loop to materialize pending tasks as aborted
                # before waiting on active workers; do not busy-spin on an event.
                continue
            if active:
                poll_interval = limits.get("sample_interval", 0.25) if pending and arm in {"feedback", "adaptive_feedback"} else None
                done, _ = concurrent.futures.wait(
                    active, timeout=poll_interval, return_when=concurrent.futures.FIRST_COMPLETED)
                if not done and pending and arm in {"feedback", "adaptive_feedback"}:
                    continue
                for future in done:
                    reservation, launched_rep, launched_task = active.pop(future)
                    active_memory -= reservation
                    record = future.result()
                    record.setdefault("run_id", limits["run_id"])
                    record.setdefault("arm", arm)
                    record.setdefault("repeat", launched_rep)
                    record.setdefault("task", launched_task[0])
                    record.setdefault("task_id", f"r{record.get('repeat', 0)}-t{record.get('task', 0)}")
                    record.setdefault("memory_request_mb", reservation)
                    record.setdefault("configured_cap_mb", None if arm == "linux_default" else reservation)
                    record.setdefault("configured_swap_mb", None if arm == "linux_default" else reservation)
                    record.setdefault("budget_mb", budget)
                    record.setdefault("reservation_mb", reservation)
                    record.setdefault("started_at_unix", time.time() - record.get("elapsed_seconds", 0))
                    record.setdefault("ended_at_unix", time.time())
                    record.setdefault("queued_at_unix", record["started_at_unix"])
                    record.setdefault("queue_seconds", max(0.0, record["started_at_unix"] - record["queued_at_unix"]))
                    record.setdefault("elapsed_seconds", 0.0)
                    record.setdefault("exit_code", -1)
                    record.setdefault("inspect_exit", -1)
                    record.setdefault("cleanup_exit", -1)
                    peak = record.get("metrics", {}).get("memory_peak_bytes")
                    if arm in {"feedback", "adaptive_feedback"} and isinstance(peak, int) and peak > 0:
                        measured = max(1, (peak + (1 << 20) - 1) // (1 << 20))
                        record["measured_memory_mb"] = measured
                    records.append(record)
    finally:
        pool.shutdown(wait=True)
    for record in records:
        record["scheduler_decisions"] = list(runtime["decisions"])
        record["observed_peak_active"] = runtime["peak_active"]
        record["observed_peak_reserved_mb"] = runtime["peak_reserved_mb"]
    return sorted(records, key=lambda r: (r["repeat"], r["task"]))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--run", action="store_true", help="execute Docker experiment explicitly (invokes sudo -n)")
    p.add_argument("--arm", choices=ARMS, default="memory_admission")
    p.add_argument("--budget-mb", type=int, default=384)
    p.add_argument("--pressure-mb", type=int, default=40,
                   help="bounded per-task pressure working set for mixed_pressure")
    p.add_argument("--pressure-hold-seconds", type=float, default=1.0,
                   help="duration that touched pressure remains resident")
    p.add_argument("--concurrency", type=int, default=2)
    p.add_argument("--static-concurrency", type=int, default=2,
                   help="per-run concurrency for static quota reference")
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--workload", choices=("cpu", "memory", "real_repo", "mixed_real", "mixed_pressure"), default="cpu")
    p.add_argument("--repo", type=Path, default=ROOT / "tools/third_party/TraceLab")
    p.add_argument("--sharing", choices=("shared", "private"), default="shared",
                   help="read-only wheelhouse mount shared by tasks or private copied inputs")
    p.add_argument("--agents", type=int, choices=(1, 2, 4, 8, 16), default=None,
                   help="number of concurrent identical mixed real-development tasks")
    p.add_argument("--shared-cache", type=Path, default=ROOT / "experiments" / "mixed-shared-wheelhouse",
                   help="prepared read-only shared wheelhouse path for shared mode")
    p.add_argument("--trace", type=Path)
    p.add_argument("--trace-manifest", type=Path, help="JSON list of {role,trace,memory_mb} entries for multitrace scheduling")
    p.add_argument("--parent-swap-max", type=int, default=0, choices=(0,), help="parent swap limit; only zero swap is supported for bounded trace replay")
    p.add_argument("--replay", type=Path, default=ROOT / "tools/third_party/agentcgroup/agentcg/memcg/multi_tenant_test/trace_replay.py")
    p.add_argument("--trace-role", default="trace")
    p.add_argument("--trace-speed", type=float, default=10.0)
    p.add_argument("--trace-base-mb", type=float, default=100.0)
    p.add_argument("--prepare-shared", action="store_true",
                   help="prepare shared wheelhouse inside output and record its cost")
    a = p.parse_args(argv)
    if not 5 <= a.repeats <= 20 and not a.trace: p.error("repeats must be 5..20")
    if a.trace and a.trace_manifest:
        p.error("use only one of --trace or --trace-manifest")
    if a.trace and (a.agents not in (None, 1) or a.concurrency != 1):
        p.error("single-trace fidelity pilot requires one worker and concurrency 1")
    if a.trace and a.budget_mb < max(512, int(a.trace_base_mb + 384)):
        p.error("trace fidelity pilot budget is below declared worker reservation")
    if not (64 <= a.budget_mb <= 8192 or a.workload in {"real_repo", "mixed_real", "mixed_pressure"}) or not 1 <= a.concurrency <= 16 or not 1 <= a.pressure_mb <= 96 or not 0.1 <= a.pressure_hold_seconds <= 10: p.error("budget, pressure, hold, or concurrency outside safe bounds")
    if a.workload in {"real_repo", "mixed_real", "mixed_pressure"}:
        a.repo = a.repo.resolve()
        if not (a.repo.is_dir() and (a.repo / ".git").exists()):
            p.error("--repo must be an existing checkout")
    out = a.output.resolve()
    if ROOT not in out.parents or out.exists() and (out.is_symlink() or not out.is_dir() or any(out.iterdir())):
        p.error("output must be an empty dedicated project subdirectory")
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    run_id = uuid.uuid4().hex[:12]
    limits = {"run_id": run_id, "memory": 192, "swap": 192, "cpus": .5, "pids": 32,
              "budget_mb": a.budget_mb, "pressure_mb": a.pressure_mb,
              "pressure_hold_seconds": a.pressure_hold_seconds,
              "workload": "mixed_real" if a.workload == "mixed_pressure" else a.workload}
    if a.trace_manifest and not a.replay.is_file():
        p.error("--replay must be an existing file")
    if a.trace_manifest:
        try:
            entries = json.loads(a.trace_manifest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            p.error(f"cannot read --trace-manifest: {exc}")
        if not isinstance(entries, list) or len(entries) < 2:
            p.error("--trace-manifest must contain at least two trace entries")
        tasks = []
        roles = set()
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict) or not all(k in entry for k in ("role", "trace", "memory_mb")):
                p.error("each trace manifest entry requires role, trace, and memory_mb")
            role = entry["role"]
            if not isinstance(role, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", role) or role in roles:
                p.error("manifest roles must be unique safe identifiers")
            roles.add(role)
            try:
                memory_mb = int(entry["memory_mb"])
            except (TypeError, ValueError):
                p.error("manifest memory_mb values must be positive integers")
            trace = Path(entry["trace"]).resolve()
            if not trace.is_file():
                p.error(f"trace not found: {trace}")
            tasks.append((index, 1, memory_mb, str(trace), role))
        if len({task[2] for task in tasks}) != 1:
            p.error("multitrace policy runs require a common per-worker cap")
        if any(task[2] <= 0 or task[2] > a.budget_mb for task in tasks):
            p.error("each per-worker cap must be positive and <= parent budget")
        limits.update(trace_replay=True, trace_manifest=str(a.trace_manifest.resolve()), trace_path=str(tasks[0][3]),
                      replay_mount=str(a.replay.resolve().parent), trace_speed=a.trace_speed,
                      trace_base_mb=a.trace_base_mb, workload="trace", trace_output_mount=str(out.resolve()))
        a.repeats = 1
    elif a.trace:
        if not a.trace.is_file() or not a.replay.is_file():
            p.error("--trace and --replay must be existing files")
        limits.update(trace_mount=str(a.trace.resolve().parent), trace_path=str(a.trace.resolve()),
                      replay_mount=str(a.replay.resolve().parent), trace_speed=a.trace_speed,
                      trace_base_mb=a.trace_base_mb, trace_role=a.trace_role, workload="trace",
                      trace_output_mount=str(out.resolve()))
    if limits.get("workload") in {"real_repo", "mixed_real", "mixed_pressure"}:
        limits["repo_mount"] = str(a.repo)
        limits["pytest_mount"] = "/opt/cv-shared/lib/python3.12/site-packages"
        if not Path(limits["pytest_mount"]).is_dir():
            limits["pytest_mount"] = "/usr/local/lib/python3.12/site-packages"
        if not Path(limits["pytest_mount"]).is_dir():
            p.error("no project-approved host pytest package directory found for read-only mount")
        if limits["workload"] in {"mixed_real", "mixed_pressure"}:
            limits["mixed_pressure"] = a.workload == "mixed_pressure"
            limits["sharing"] = a.sharing
            limits["pressure_mb"] = a.pressure_mb
            limits["pressure_hold_seconds"] = a.pressure_hold_seconds
            limits["wheelhouse_mount"] = str(Path(MIXED_WHEELHOUSE).resolve())
            limits["c_source_mount"] = str((ROOT / MIXED_C_SOURCE).resolve())
            limits["pip_mount"] = "/opt/cv-shared/lib/python3.12/site-packages/pip"
            if a.prepare_shared:
                staged = out / "prepared-wheelhouse"
                prep_start = time.monotonic()
                shutil.copytree(limits["wheelhouse_mount"], staged)
                preparation = {"mode": "shared", "elapsed_seconds": time.monotonic() - prep_start,
                               "bytes": sum(f.stat().st_size for f in staged.glob("*.whl")),
                               "files": {f.name: __import__("hashlib").sha256(f.read_bytes()).hexdigest() for f in staged.glob("*.whl")}}
                (out / "preparation.json").write_text(json.dumps(preparation, sort_keys=True) + "\\n")
                limits["shared_cache_mount"] = str(staged.resolve())
            else:
                limits["shared_cache_mount"] = str(a.shared_cache.resolve())
            if a.sharing == "shared":
                shared_path = Path(limits["shared_cache_mount"])
                source = Path(limits["wheelhouse_mount"])
                if not shared_path.is_dir() or not os.access(shared_path, os.R_OK | os.X_OK):
                    p.error("shared cache must be an existing readable directory; prepare it before timed runs")
                if {f.name: __import__("hashlib").sha256(f.read_bytes()).hexdigest() for f in shared_path.glob("*.whl")} != {f.name: __import__("hashlib").sha256(f.read_bytes()).hexdigest() for f in source.glob("*.whl")}:
                    p.error("shared cache content differs from source wheelhouse")
            for path in (limits["wheelhouse_mount"], limits["pip_mount"], limits["c_source_mount"]):
                if not Path(path).exists():
                    p.error(f"mixed workload input unavailable: {path}")
    if a.trace_manifest and not a.replay.is_file():
        p.error("--replay must be an existing file")
    tasks = tasks if a.trace_manifest else ([(0, 1, max(512, int(a.trace_base_mb + 384)))] if a.trace else
             MIXED_PRESSURE_TASKS if a.workload == "mixed_pressure" else MIXED_REAL_TASKS if a.workload == "mixed_real" else REAL_REPO_TASKS if a.workload == "real_repo" else TASKS)
    if a.trace or a.trace_manifest:
        limits.update(task_timeout=180, trace_replay=True)
        if not a.trace_manifest and a.budget_mb < tasks[0][2]:
            p.error("budget must reserve the single trace container cap")
        if len({task[2] for task in tasks}) != 1:
            p.error("matched trace policy comparisons require one common per-worker cap")
        limits["memory"] = tasks[0][2]
        limits["pids"] = 32
        limits["cpus"] = 1.0
    if a.trace_manifest:
        if any(task[2] > a.budget_mb for task in tasks):
            p.error("each per-worker cap must be <= parent budget")
        if len({task[2] for task in tasks}) != 1:
            p.error("multitrace policy runs require a common per-worker cap")
    if a.trace or a.trace_manifest:
        limits["trace_memory"] = tasks[0][2]
        limits["memory"] = tasks[0][2]
        limits["pids"] = 32
        limits["cpus"] = 1.0
    if a.agents is not None:
        if a.workload not in {"mixed_real", "mixed_pressure", "memory"} and not a.trace:
            p.error("--agents scaling is restricted to mixed_real, mixed_pressure, or memory")
        if a.workload in {"mixed_real", "mixed_pressure"}:
            tasks = [(i, 1, 128) for i in range(a.agents)]
        else:
            tasks = [(i, 1, 128) for i in range(a.agents)]
        if a.budget_mb < a.concurrency * 128:
            p.error("--budget-mb must reserve the full cap for every concurrently active agent")
    if a.repeats * (a.agents if a.agents is not None else len(tasks)) > 320:
        p.error("total scheduled tasks must be <= 320")
    schedule = admission(tasks, a.budget_mb, a.concurrency)
    print(json.dumps({"mode": "run" if a.run else "dry-run", "arm": a.arm,
                      "workload": a.workload,
                      "reservation_semantics": ("fixed-concurrency-overcommit"
                                                 if a.arm == "fixed_concurrency"
                                                 else "hard-container-cap-budget"),
                      "tasks": len(schedule) * a.repeats, "repeats": a.repeats,
                      "planned_concurrency": a.concurrency, "budget_mb": a.budget_mb,
                      "image": IMAGE}))
    if not a.run:
        return 0
    if a.trace or a.trace_manifest:
        available = _host_mem_available_bytes()
        reserve = 8 * 1024**3
        if available is None or available < a.budget_mb * 1024 * 1024 + reserve:
            print(f"host headroom insufficient: available={available}, required={a.budget_mb * 1024 * 1024 + reserve}", file=sys.stderr)
            return 2
    if a.trace or a.trace_manifest:
        for path, permission in ((ROOT, "--x"), (ROOT / "experiments", "--x"), (out, "rwx")):
            acl_out = subprocess.run(["sudo", "-n", "setfacl", "-m", f"u:65534:{permission}", str(path)],
                                     stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False)
            if acl_out.returncode:
                raise RuntimeError(f"grant dedicated output access to container uid failed for {path}: {acl_out.stderr.strip()}")
    limits["host_mem_available_initial_bytes"] = available if a.trace or a.trace_manifest else None
    limits["host_reserve_bytes"] = 8 * 1024**3
    (out / "condition.json").write_text(json.dumps({
        "run_id": run_id, "arm": a.arm, "reservation_semantics": (
            "fixed-concurrency-overcommit" if a.arm == "fixed_concurrency" else "hard-container-cap-budget"),
        "tasks": [{"task": task[0], "arrival_index": index,
                   "trace": task[3] if len(task) > 3 else None,
                   "role": task[4] if len(task) > 4 else None,
                   "memory_cap_mb": task[2]} for index, task in enumerate(tasks)],
        "replay": str(a.replay.resolve()) if a.trace or a.trace_manifest else None,
        "trace_speed": a.trace_speed if a.trace or a.trace_manifest else None,
        "trace_base_mb": a.trace_base_mb if a.trace or a.trace_manifest else None,
        "parent_budget_mb": a.budget_mb, "parent_swap_max": a.parent_swap_max,
        "parent_cpu_quota": f"{max(1, a.concurrency * 50)}%",
        "parent_tasks_max": max(64, a.concurrency * limits["pids"] + 16),
        "worker_memory_mb": tasks[0][2] if a.trace or a.trace_manifest else None,
        "worker_swap_mb": tasks[0][2] if a.trace or a.trace_manifest else None,
        "worker_cpu_quota": limits["cpus"], "worker_pids_max": limits["pids"],
        "host_reserve_bytes": limits["host_reserve_bytes"],
        "host_mem_available_initial_bytes": limits.get("host_mem_available_initial_bytes"),
        "output_directory": str(out.resolve()),
    }, sort_keys=True, indent=2) + "\\n", encoding="utf-8")
    if os.geteuid() != 0 and subprocess.run(["sudo", "-n", "true"], stdin=subprocess.DEVNULL,
                                            capture_output=True).returncode != 0:
        print("Docker execution requires sudo -n; no password prompt will be attempted", file=sys.stderr)
        return 2
    parent = None
    try:
        parent = create_parent_envelope(run_id, a.budget_mb, a.concurrency, limits["pids"])
        parent_cgroup = _parent_control_group(parent["properties"])
        live_parent = _parent_snapshot({"parent_cgroup": parent_cgroup})
        if not live_parent.get("available"):
            raise RuntimeError(f"parent cgroup unavailable for fail-closed policy: {live_parent}")
        limits["parent_cgroup"] = parent_cgroup
        limits["parent_slice"] = parent["unit"]
        limits["parent_limits_snapshot"] = live_parent
        limits["expected_parent_limits"] = {
            "memory_max_bytes": a.budget_mb * 1024 * 1024,
            "memory_swap_max_bytes": 0,
            "pids_max": max(64, a.concurrency * limits["pids"] + 16),
        }
        (out / "parent_envelope.json").write_text(json.dumps({**parent, "live_snapshot": live_parent}, sort_keys=True) + "\n", encoding="utf-8")
        records = dispatch(schedule, a.repeats, a.arm, a.concurrency, a.budget_mb, limits)
        decisions = records[0].get("scheduler_decisions", []) if records else []
        with (out / "schedule.jsonl").open("x", encoding="utf-8") as f:
            for decision in decisions:
                f.write(json.dumps(decision, sort_keys=True) + "\n")
        with (out / "results.jsonl").open("x") as f:
            for rec in records:
                f.write(json.dumps(rec, sort_keys=True) + "\n")
    except (subprocess.TimeoutExpired, OSError, RuntimeError) as exc:
        (out / "failure.txt").write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
        print(f"experiment interrupted: {exc}", file=sys.stderr)
        return 1
    finally:
        if a.trace or a.trace_manifest:
            for path in (out, ROOT / "experiments", ROOT):
                subprocess.run(["sudo", "-n", "setfacl", "-x", "u:65534", str(path)],
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False)
        if parent:
            try:
                remove_parent_envelope(parent)
                (out / "parent_cleanup.json").write_text(json.dumps({"removed": True, "unit": parent["unit"]}) + "\n")
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as cleanup_exc:
                (out / "parent_cleanup.json").write_text(json.dumps({"removed": False, "error": str(cleanup_exc)}) + "\n")
    return 0 if len(records) == len(schedule) * a.repeats and all(r["exit_code"] == 0 for r in records) else 1


if __name__ == "__main__":
    raise SystemExit(main())
