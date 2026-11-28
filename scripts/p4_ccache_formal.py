#!/usr/bin/env python3
"""P4 ccache/resource runner: pilot gates precede the formal 4x5 matrix."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "rust:1.88-bookworm@sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0"
CCACHE = ROOT / "ccache-build-formal" / "ccache"
SEED_CACHE = ROOT / "experiments/p3-shared-cache-20261128-r1/retry-3/cache"
SEED_WORK = ROOT / "experiments/p3-shared-cache-20261128-r1/retry-3"
BUDGET_MB, CHILD_MB, CHILD_CPUS, CHILD_PIDS = 512, 128, "0.5", 32
WORKERS = 4
TASK_TIMEOUT, BATCH_TIMEOUT, OUTER_TIMEOUT = 60, 120, 1800


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def run(cmd, **kwargs):
    kwargs.setdefault("text", True)
    kwargs.setdefault("capture_output", True)
    if "input" not in kwargs:
        kwargs.setdefault("stdin", subprocess.DEVNULL)
    return subprocess.run(cmd, check=False, **kwargs)


def create_slice(run_id: str) -> dict:
    unit = f"arsb-p4-{run_id}.slice"
    path = Path("/run/systemd/system") / unit
    content = "[Unit]\nDescription=ARSB P4 common envelope\n\n[Slice]\n" \
              f"MemoryMax={BUDGET_MB}M\nCPUQuota=200%\nTasksMax=80\n"
    r = run(["sudo", "-n", "tee", str(path)], input=content)
    if r.returncode:
        raise RuntimeError(f"install slice: {r.stderr.strip()}")
    for cmd in (("chmod", "0644", str(path)), ("systemctl", "daemon-reload"),
                ("systemctl", "start", unit)):
        argv = ["sudo", "-n", *cmd]
        r = run(argv)
        if r.returncode:
            raise RuntimeError(f"start slice ({' '.join(cmd)}): {r.stderr.strip()}")
    props = run(["sudo", "-n", "systemctl", "show", unit,
                 "--property=ControlGroup,MemoryMax,CPUQuotaPerSecUSec,TasksMax", "--no-pager"])
    if props.returncode:
        raise RuntimeError(f"inspect slice: {props.stderr.strip()}")
    control = next((x.split("=", 1)[1] for x in props.stdout.splitlines()
                    if x.startswith("ControlGroup=")), "")
    return {"unit": unit, "path": str(path), "properties": props.stdout,
            "cgroup": str(Path("/sys/fs/cgroup") / control.lstrip("/"))}


def remove_slice(parent: dict):
    if not parent:
        return
    run(["sudo", "-n", "systemctl", "stop", parent["unit"]])
    run(["sudo", "-n", "rm", "-f", parent["path"]])
    run(["sudo", "-n", "systemctl", "daemon-reload"])


def cache_tree(path: Path) -> dict:
    rows = []
    for p in sorted(path.rglob("*")):
        if p.is_file():
            rows.append(f"{p.relative_to(path)} {p.stat().st_size} {p.stat().st_mode & 0o777}")
    blob = "\n".join(rows).encode()
    return {"files": len(rows), "bytes": sum(int(x.split()[1]) for x in rows),
            "listing_sha256": hashlib.sha256(blob).hexdigest()}


def workspace(output: Path, group: str, round_no: int, worker: int) -> Path:
    d = output / "workspaces" / group / f"round-{round_no}" / f"worker-{worker}"
    d.mkdir(parents=True, exist_ok=True)
    for name, source in (("main.c", SEED_WORK / "workspace/main.c"), ("p3.h", SEED_WORK / "include/p3.h")):
        shutil.copy2(source, d / name)
    return d


def live_cgroup(name: str) -> dict:
    state = run(["sudo", "-n", "docker", "inspect", "--format", "{{.State.Pid}}", name], timeout=5)
    if state.returncode or not state.stdout.strip().isdigit():
        return {"available": False, "reason": state.stderr.strip() or "pid unavailable"}
    pid = int(state.stdout.strip())
    try:
        cg = next(x.split(":", 2)[2].lstrip("/") for x in Path(f"/proc/{pid}/cgroup").read_text().splitlines()
                  if x.startswith("0::"))
        base = Path("/sys/fs/cgroup") / cg
        def read(n):
            p = base / n
            return p.read_text().strip() if p.exists() else None
        return {"available": True, "pid": pid, "path": str(base),
                "memory.max": read("memory.max"), "memory.swap.max": read("memory.swap.max"),
                "cpu.max": read("cpu.max"), "pids.max": read("pids.max"),
                "memory.current": read("memory.current"), "memory.peak": read("memory.peak"),
                "memory.events": read("memory.events"), "cpu.stat": read("cpu.stat")}
    except (OSError, StopIteration) as exc:
        return {"available": False, "pid": pid, "reason": str(exc)}


def docker_command(name, work: Path, cache: Path, shared: bool, parent: dict) -> list[str]:
    # Keep physical workspace paths identical across arms; /work is the fixed
    # container-visible path used by CCACHE_BASEDIR and the command line.
    mounts = ["--mount", f"type=bind,src={work},dst=/work,readonly",
              "--mount", f"type=bind,src={cache},dst=/ccache-dir," + ("readonly" if shared else "rw"),
              "--mount", f"type=bind,src={CCACHE},dst=/ccache,readonly",
              "--mount", f"type=bind,src={ROOT / 'experiments/p3-shared-cache-20261128-r1/retry-3/include'},dst=/include,readonly"]
    for src, dst in (("/lib/x86_64-linux-gnu", "/lib/x86_64-linux-gnu"),
                     ("/usr/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu"),
                     ("/lib64", "/lib64"), ("/usr/libexec/gcc", "/usr/libexec/gcc"),
                     ("/usr/lib/gcc", "/usr/lib/gcc")):
        mounts += ["--mount", f"type=bind,src={src},dst={dst},readonly"]
    for src, dst in (("/usr/bin/gcc-13", "/usr/bin/gcc"), ("/usr/bin/g++-13", "/usr/bin/g++"),
                     ("/usr/bin/x86_64-linux-gnu-as", "/usr/bin/as"), ("/usr/bin/x86_64-linux-gnu-ld", "/usr/bin/ld"),
                     ("/usr/lib/x86_64-linux-gnu/libbfd-2.42-system.so", "/usr/lib/x86_64-linux-gnu/libbfd-2.42-system.so")):
        mounts += ["--mount", f"type=bind,src={src},dst={dst},readonly"]
    env = ["--env", "CCACHE_DIR=/ccache-dir", "--env", "CCACHE_LOGFILE=/tmp/ccache.log",
           "--env", "CCACHE_BASEDIR=/work", "--env", "LC_ALL=C"]
    if shared:
        env += ["--env", "CCACHE_READONLY=true"]
    code = r'''set -eu
printf '__P4_CGROUP__ memory.max=%s swap.max=%s cpu.max=%s pids.max=%s\n' "$(cat /sys/fs/cgroup/memory.max)" "$(cat /sys/fs/cgroup/memory.swap.max)" "$(cat /sys/fs/cgroup/cpu.max)" "$(cat /sys/fs/cgroup/pids.max)"
python3 -c 'import mmap,time; n=40*1024*1024; f=open("/tmp/pressure","w+b"); f.truncate(n); m=mmap.mmap(f.fileno(),n); [m.__setitem__(i,1) for i in range(0,n,4096)]; time.sleep(.25)'
for pass_no in 1 2; do
  /ccache gcc -I/include -O2 -Wall -c /work/main.c -o /tmp/worker.o
  /ccache g++ /tmp/worker.o -o /tmp/worker
  /tmp/worker
  printf '__P4_PASS__ %s\n' "$pass_no"
done
printf '__P4_METRICS__ memory.current=%s memory.peak=%s pids.peak=%s\n' "$(cat /sys/fs/cgroup/memory.current)" "$(cat /sys/fs/cgroup/memory.peak)" "$(cat /sys/fs/cgroup/pids.peak)"
sha256sum /tmp/worker.o /tmp/worker
cat /tmp/ccache.log
'''
    return ["docker", "run", "--pull=never", "--name", name, "--rm", "--network=none", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user", "65534:65534",
            "--memory", f"{CHILD_MB}m", "--memory-swap", f"{CHILD_MB}m", "--cpus", CHILD_CPUS,
            "--pids-limit", str(CHILD_PIDS), "--cgroup-parent", parent["unit"], "--tmpfs", "/tmp:rw,exec,size=160m"] \
           + env + mounts + [IMAGE, "sh", "-ceu", code]


def one_worker(group, round_no, worker, output, shared, parent):
    work = workspace(output, group, round_no, worker)
    cache = (output / "private-cache" / group / f"round-{round_no}-worker-{worker}") if not shared else SEED_CACHE
    if not shared:
        cache.mkdir(parents=True, exist_ok=True)
        cache.chmod(0o777)
    name = f"arsb-p4-{uuid.uuid4().hex[:12]}"
    started = time.time(); live = []
    cmd = docker_command(name, work, cache, shared, parent)
    proc = None; inspect = None; cleanup = None; error = None
    try:
        proc = subprocess.Popen(["sudo", "-n", *cmd], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = time.monotonic() + TASK_TIMEOUT
        while proc.poll() is None and time.monotonic() < deadline:
            live.append({"at": time.time(), **live_cgroup(name)})
            time.sleep(.05)
        if proc.poll() is None:
            proc.kill(); error = "worker timeout"
        out, err = proc.communicate(timeout=10)
        inspect = run(["sudo", "-n", "docker", "inspect", name], timeout=10)
    except Exception as exc:
        out, err = "", ""; error = str(exc)
    finally:
        cleanup = run(["sudo", "-n", "docker", "rm", "-f", name], timeout=10)
    text = out + "\n" + err
    log = output / "logs" / group / f"round-{round_no}-worker-{worker}.log"
    log.parent.mkdir(parents=True, exist_ok=True); log.write_text(text)
    return {"group": group, "round": round_no, "worker": worker, "shared": shared,
            "workspace": str(work), "cache": str(cache), "started_at": started,
            "ended_at": time.time(), "elapsed_seconds": time.time() - started,
            "exit_code": proc.returncode if proc else -1, "success": bool(proc and proc.returncode == 0),
            "error": error, "stdout": out, "stderr": err, "log": str(log), "live_cgroup": live,
            "inspect": inspect.stdout if inspect else "", "cleanup_exit": cleanup.returncode if cleanup else -1,
            "output_hashes": [x.split()[0] for x in text.splitlines() if len(x.split()) == 2 and len(x.split()[0]) == 64],
            "direct_cache_hits": text.count("Result: direct_cache_hit"),
            "local_storage_hits": text.count("Result: local_storage_hit"),
            "cache_misses": text.count("Result: cache_miss"),
            "local_storage_writes": text.count("local_storage_write")}


def run_batch(group, output, shared, parent, round_no, admitted):
    started = time.time()
    rows = []
    # G0/G2 submit all four immediately. G1/G3 retain the existing admission
    # reservation rule: four 128-MiB requests under a 512-MiB envelope, max 2.
    max_active = 4 if not admitted else 2
    pending = list(range(WORKERS)); active = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        while pending or active:
            while pending and len(active) < max_active:
                w = pending.pop(0); active[pool.submit(one_worker, group, round_no, w, output, shared, parent)] = w
            if active:
                done, _ = concurrent.futures.wait(active, timeout=0.05,
                                                  return_when=concurrent.futures.FIRST_COMPLETED)
                for f in done:
                    rows.append(f.result()); del active[f]
    return {"group": group, "round": round_no, "batch_started_at": started,
            "batch_ended_at": time.time(), "makespan_seconds": time.time() - started,
            "rows": sorted(rows, key=lambda x: x["worker"]), "success": all(x["success"] for x in rows)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--formal", action="store_true", help="run formal rounds after all pilots pass")
    args = ap.parse_args(); output = args.output.resolve(); output.mkdir(parents=True, exist_ok=True)
    manifest = {"image": IMAGE, "ccache": str(CCACHE), "ccache_sha256": sha256(CCACHE),
                "compiler": "/usr/bin/gcc-13", "compiler_sha256": sha256(Path("/usr/bin/gcc-13")),
                "input_sha256": {x: sha256(SEED_WORK / ("workspace" if x == "main.c" else "include") / x) for x in ("main.c", "p3.h")},
                "seed_cache": str(SEED_CACHE), "seed_cache_tree_before": cache_tree(SEED_CACHE),
                "envelope": {"parent_memory_mb": BUDGET_MB, "parent_cpu_percent": 200, "parent_pids": 80,
                             "child_memory_mb": CHILD_MB, "child_swap_mb": CHILD_MB, "child_cpus": CHILD_CPUS,
                             "child_pids": CHILD_PIDS, "task_timeout": TASK_TIMEOUT, "batch_timeout": BATCH_TIMEOUT},
                "pilot_source": "new P4 runner; edac8d7 pilot excluded and untouched"}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    run_id = uuid.uuid4().hex[:12]; parent = create_slice(run_id); manifest["parent"] = parent
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    groups = [("G0", False, False), ("G1", False, True), ("G2", True, False), ("G3", True, True)]
    all_batches = []; pilot_ok = True
    try:
        for group, shared, admitted in groups:
            attempts = []
            for attempt in range(2):
                batch = run_batch(group, output, shared, parent, -(attempt + 1), admitted)
                batch["attempt"] = attempt + 1; attempts.append(batch)
                (output / "pilot.jsonl").open("a").write(json.dumps(batch) + "\n")
                valid = batch["success"] and all((not shared and r["local_storage_writes"] > 0 or shared and r["direct_cache_hits"] > 0 and r["local_storage_hits"] > 0) for r in batch["rows"])
                if valid:
                    break
            if not valid:
                pilot_ok = False
                (output / "pilot-failure.json").write_text(json.dumps({"group": group, "attempts": attempts}, indent=2) + "\n")
                break
            all_batches.extend(attempts[-1:])
        if pilot_ok and args.formal:
            for round_no in range(1, 6):
                for group, shared, admitted in groups:
                    batch = run_batch(group, output, shared, parent, round_no, admitted)
                    all_batches.append(batch)
                    with (output / "results.jsonl").open("a") as f: f.write(json.dumps(batch) + "\n")
                    if not batch["success"]:
                        raise RuntimeError(f"formal failure in {group} round {round_no}; preserved artifacts")
        elif not pilot_ok:
            print("pilot gate failed; formal matrix was not run", file=sys.stderr)
            return 2
    finally:
        manifest["seed_cache_tree_after"] = cache_tree(SEED_CACHE)
        manifest["pilot_gate_passed"] = pilot_ok
        manifest["formal_completed"] = bool(pilot_ok and args.formal)
        (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        remove_slice(parent)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
