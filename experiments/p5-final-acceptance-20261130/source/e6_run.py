#!/usr/bin/env python3
"""Phase 6 genuine local Claude multi-agent run with bounded resources and evidence."""
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path

ROLES = ("planner", "implementer", "tester")
IMAGE = "python:3.12.8-slim@sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0"
MAX_OUTPUT = 65536

def emit(log, event, **fields):
    log.write(json.dumps({"timestamp": time.time(), "event": event, **fields}, sort_keys=True) + "\n"); log.flush()

def snapshot(pid):
    result = {"timestamp": time.time(), "pid": pid}
    try:
        fields = dict(line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)
        result["memory_rss_kb"] = int(fields.get("VmRSS", "0 kB").split()[0])
        result["memory_peak_kb"] = int(fields.get("VmPeak", "0 kB").split()[0])
        result["threads"] = int(fields.get("Threads", "0").split()[0])
        result["available"] = True
    except (OSError, ValueError):
        result["available"] = False
    return result

def prompt(role, task, handoff):
    rules = {
        "planner": "Inspect the task and write PLAN.md only. Define a small real Python change and exact tests for the implementer.",
        "implementer": "Read PLAN.md, implement the requested change in this workspace, and write RESULT.md. Create source and tests; run tests if possible. Do not access outside this workspace.",
        "tester": "Read the handed-off implementation and RESULT.md. Run the tests, fix only defects needed for correctness, and write REVIEW.md with commands and results. Do not access outside this workspace.",
    }
    context = "\n\n".join(f"{k.upper()} HANDOFF:\n{v}" for k, v in handoff.items())
    return f"You are the {role} agent. {rules[role]}\n\nTASK:\n{task}\n\n{context}".strip()

def run_agent(cli, role, cwd, text, timeout, log, monitor):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TERM": "dumb"}
    command = [cli, "--print", "--output-format", "text", "--permission-mode", "acceptEdits"]
    started = time.time(); proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env=env)
    samples = []; stop = threading.Event()
    def sample():
        while not stop.is_set(): samples.append(snapshot(proc.pid)); stop.wait(.2)
    thread = threading.Thread(target=sample, daemon=True); thread.start()
    try:
        out, err = proc.communicate(text.encode(), timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill(); out, err = proc.communicate(); raise RuntimeError(f"{role} timed out")
    finally:
        stop.set(); thread.join(timeout=1)
    if len(out) > MAX_OUTPUT: raise RuntimeError(f"{role} output exceeded {MAX_OUTPUT} bytes")
    record = {"role": role, "exit_code": proc.returncode, "elapsed_seconds": time.time()-started, "stdout": out.decode(errors="replace"), "stderr": err.decode(errors="replace")[-4000:], "resource_samples": samples}
    emit(log, "agent_finished", **record); monitor[role] = record
    if proc.returncode: raise RuntimeError(f"{role} failed with exit {proc.returncode}")
    return record["stdout"]

def handoff(source, dest):
    copied = []
    for path in sorted(source.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.name.startswith("."): continue
        rel = path.relative_to(source)
        target = dest / rel; target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes()); target.chmod(0o600); copied.append(rel.as_posix())
    return copied

def docker_test(run, project):
    wheelhouse = Path("/workspace/projects/agent-resource-sandbox/.goal/e4-independent-v1/artifacts/20261126T174707Z-637462/wheels")
    src = project / "src"; tests = project / "tests"
    cmd = ["sudo", "-n", "docker", "run", "--rm", "--network=none", "--user", "21001:21001", "--memory=256m", "--memory-swap=256m", "--cpus", "1", "--pids-limit", "64", "--mount", f"type=bind,src={src},dst=/src,readonly", "--mount", f"type=bind,src={tests},dst=/tests,readonly", "--mount", f"type=bind,src={wheelhouse},dst=/wheelhouse,readonly", "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=64m", IMAGE, "sh", "-ceu", "export PYTHONPATH=/src && python -m venv /tmp/venv && /tmp/venv/bin/python -m pip install --no-index --find-links=/wheelhouse pytest==8.3.4 && /tmp/venv/bin/python -m pytest -q -o cache_dir=/tmp/pytest-cache /tests"]
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90)
    emit(run, "final_container_test", exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr[-4000:], image=IMAGE, wheelhouse=str(wheelhouse), network="none")
    if result.returncode: raise RuntimeError("final isolated container test failed")

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--task", default="Implement a small add(a, b) utility with tests, using a clear source layout."); ap.add_argument("--confirm-local-claude-cli", action="store_true"); ap.add_argument("--cli", default="claude"); ap.add_argument("--timeout", type=int, default=300); ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args(argv)
    if not a.confirm_local_claude_cli: ap.error("refusing model invocation without --confirm-local-claude-cli")
    cli = shutil.which(a.cli)
    if not cli: ap.error("Claude CLI not found")
    a.output.mkdir(parents=True, exist_ok=False); log = (a.output / "events.jsonl").open("x")
    monitor = {}; handoffs = {}; outputs = {}
    with tempfile.TemporaryDirectory(prefix="e6-agents-", dir=a.output) as td:
        base = Path(td); project = base / "project"; project.mkdir()
        for role in ROLES: (base / role).mkdir(mode=0o700)
        emit(log, "run_started", roles=list(ROLES), task=a.task, resource_policy={"max_active_agents": 1, "memory_reservation_mb": 512}, shared_resource="readonly e4 wheelhouse", credentials="host CLI only; not mounted into container")
        previous = {}
        for role in ROLES:
            workspace = base / role
            if role != "planner":
                copied = handoff(base / ROLES[ROLES.index(role)-1], workspace); handoffs[role] = copied; emit(log, "artifact_handoff", from_role=ROLES[ROLES.index(role)-1], to_role=role, files=copied)
            outputs[role] = run_agent(cli, role, workspace, prompt(role, a.task, previous), max(30, a.timeout // 3), log, monitor)
            previous[role] = outputs[role]
        # The model-produced project is explicitly exchanged into the final project after review.
        for path in sorted((base / "tester").rglob("*")):
            if path.is_file() and path.name not in {"PLAN.md", "RESULT.md", "REVIEW.md"}:
                rel = path.relative_to(base / "tester"); target = project / rel; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(path.read_bytes())
        emit(log, "artifact_exchange", source="tester", destination="project", files=[p.relative_to(project).as_posix() for p in project.rglob("*") if p.is_file()])
        docker_test(log, project)
        summary = {"roles": list(ROLES), "passed": True, "evidence": str(a.output / "events.jsonl"), "resource_samples": monitor, "artifacts_sha256": {p.relative_to(project).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in project.rglob("*") if p.is_file()}}
        emit(log, "run_finished", **summary); (a.output / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary, sort_keys=True)); return 0

if __name__ == "__main__": raise SystemExit(main())
