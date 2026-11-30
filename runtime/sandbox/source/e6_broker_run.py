#!/usr/bin/env python3
"""Run serial model roles in network-isolated Docker sandboxes via a scoped host broker."""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.client
import importlib.util
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

ROLES = ("planner", "implementer", "tester")
IMAGE = "python:3.12.8-slim@sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0"
WHEELHOUSE = Path("/workspace/projects/agent-resource-sandbox/.goal/e4-independent-v1/artifacts/20261126T174707Z-637462/wheels")
ROOT = Path(__file__).resolve().parents[2]
_CGROUP_SPEC = importlib.util.spec_from_file_location("e6_cgroup_metrics", ROOT / "scripts" / "cgroup_metrics.py")
if _CGROUP_SPEC is None or _CGROUP_SPEC.loader is None:
    raise RuntimeError("cannot load validated cgroup metrics helper")
_CGROUP = importlib.util.module_from_spec(_CGROUP_SPEC)
_CGROUP_SPEC.loader.exec_module(_CGROUP)
MAX_BODY = 2 * 1024 * 1024
MAX_ARTIFACT_FILE = 512 * 1024
MAX_HANDOFF_TOTAL = 2 * 1024 * 1024
MAX_REQUESTS = 96
BROKER_DEADLINE = 900
SETTINGS = Path.home() / ".claude" / "settings.json"
BROKER_TOKEN = ""
ALLOWED_MODEL = ""
MODEL_ENV: dict[str, str] = {}
BROKER_EXPIRES = 0.0
BROKER_REQUESTS = 0
BROKER_LOG: Path | None = None

SHIM = '''import socket,threading
p="/broker.sock"
def relay(c):
 s=socket.socket(socket.AF_UNIX); s.connect(p)
 def cp(a,b):
  try:
   while True:
    d=a.recv(65536)
    if not d: break
    b.sendall(d)
  except OSError: pass
  try: b.shutdown(socket.SHUT_WR)
  except OSError: pass
 t=threading.Thread(target=cp,args=(c,s)); t.start(); cp(s,c); t.join(); c.close(); s.close()
l=socket.socket(); l.bind(("127.0.0.1",1455)); l.listen(8)
while True:
 c,_=l.accept(); threading.Thread(target=relay,args=(c,),daemon=True).start()
'''


def emit(log: Path, event: str, **fields: object) -> None:
    with log.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"timestamp": time.time(), "event": event, **fields}, sort_keys=True) + "\n")


def snapshot(pid: int) -> dict[str, object]:
    try:
        values = dict(line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines() if ":" in line)
        return {"timestamp": time.time(), "rss_kb": int(values["VmRSS"].split()[0]), "peak_kb": int(values["VmPeak"].split()[0]), "threads": int(values["Threads"].split()[0])}
    except (OSError, KeyError, ValueError):
        return {"timestamp": time.time(), "available": False}


def docker_run(*args: str, timeout: float | None = None) -> subprocess.CompletedProcess:
    result = subprocess.run(["sudo", "-n", "docker", *args], capture_output=True, timeout=timeout)
    return subprocess.CompletedProcess(result.args, result.returncode, result.stdout.decode(errors="replace"), result.stderr.decode(errors="replace"))


def live_host_snapshot() -> dict[str, object]:
    """Read host cgroup counters without mutating host policy or cgroups."""
    try:
        return {"available": True, **_CGROUP.snapshot(Path("/sys/fs/cgroup"))}
    except (OSError, ValueError):
        return {"available": False}


def feedback_admission_decision(previous: dict[str, object] | None, active: int, budget_mb: int) -> dict[str, object]:
    """Make a bounded admission decision from live host metrics, fail closed."""
    sample = live_host_snapshot()
    memory = sample.get("memory_current_bytes")
    pressure_data = sample.get("memory_pressure") if isinstance(sample.get("memory_pressure"), dict) else {}
    pressure_some = pressure_data.get("some", {}) if isinstance(pressure_data, dict) else {}
    pressure = float(pressure_some.get("avg10", 0.0) or 0.0)
    memory_stat = sample.get("memory_stat") if isinstance(sample.get("memory_stat"), dict) else {}
    measured_memory = memory if isinstance(memory, int) else sum(int(memory_stat.get(key, 0) or 0) for key in ("anon", "file", "kernel"))
    meminfo = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            meminfo[key] = int(value.strip().split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    available_bytes = meminfo.get("MemAvailable")
    max_bytes = budget_mb * 1024 * 1024
    available = bool(sample.get("available")) and isinstance(available_bytes, int) and isinstance(pressure_some, dict)
    if not available:
        action, reason = "hold", "host_metrics_unavailable"
    elif pressure >= 1.0 or available_bytes < max_bytes:
        action, reason = "hold", "host_memory_pressure"
    else:
        action, reason = "admit", "host_metrics_below_watermark"
    return {"timestamp": time.time(), "action": action, "reason": reason, "active_roles": active,
            "budget_mb": budget_mb, "sampled_memory_bytes": available_bytes if available else None,
            "sampled_pressure_avg10": pressure if available else None, "sample": sample,
            "previous_action": previous.get("action") if previous else None}


def cgroup_sample(name: str) -> dict[str, object]:
    result = docker_run("inspect", "--format", "{{.State.Pid}}", name, timeout=10)
    if result.returncode or not result.stdout.strip():
        return {"timestamp": time.time(), "available": False}
    try:
        pid = int(result.stdout.strip())
        relative = next(line.split(":", 2)[2] for line in Path(f"/proc/{pid}/cgroup").read_text().splitlines() if line.startswith("0::"))
    except (OSError, StopIteration, ValueError):
        return {"timestamp": time.time(), "available": False, "container": name}
    base = Path("/sys/fs/cgroup") / relative.lstrip("/")
    sample: dict[str, object] = {"timestamp": time.time(), "container": name, "container_pid": pid, "cgroup_path": str(base)}
    try:
        sample.update(_CGROUP.snapshot(base))
        sample["available"] = sample.get("memory_current_bytes") is not None
    except (OSError, ValueError):
        sample["available"] = False
    return sample


def host_chown(path: Path, uid: int, gid: int | None = None) -> None:
    owner = f"{uid}:{uid if gid is None else gid}"
    result = subprocess.run(["sudo", "-n", "chown", "-R", owner, str(path)], capture_output=True, text=True, timeout=20)
    if result.returncode:
        raise RuntimeError(f"cannot assign sandbox ownership for {path}: {result.stderr[-500:]}")


def host_chmod(path: Path, mode: str) -> None:
    result = subprocess.run(["sudo", "-n", "chmod", mode, str(path)], capture_output=True, text=True, timeout=20)
    if result.returncode:
        raise RuntimeError(f"cannot set sandbox permissions for {path}: {result.stderr[-500:]}")


def host_chmod_tree(path: Path) -> None:
    result = subprocess.run(["sudo", "-n", "find", str(path), "-type", "d", "-exec", "chmod", "755", "{}", ";", "-o", "-type", "f", "-exec", "chmod", "644", "{}", ";"], capture_output=True, text=True, timeout=20)
    if result.returncode:
        raise RuntimeError(f"cannot expose final verification tree: {result.stderr[-500:]}")


def container_sample(name: str) -> dict[str, object]:
    sample = cgroup_sample(name)
    if sample.get("available") is False:
        return sample
    sample["init_pid_rss"] = snapshot(int(sample["container_pid"]))
    return sample


class Broker(socketserver.UnixStreamServer):
    allow_reuse_address = True


class Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        global BROKER_REQUESTS
        if time.monotonic() > BROKER_EXPIRES or BROKER_REQUESTS >= MAX_REQUESTS:
            self.wfile.write(b"HTTP/1.1 429 Too Many Requests\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        BROKER_REQUESTS += 1
        lines = []
        while True:
            line = self.rfile.readline(65536)
            if not line or line == b"\r\n":
                break
            lines.append(line.rstrip(b"\r\n"))
        if not lines:
            return
        method_path = lines[0].split()
        method = method_path[0].decode("ascii", "ignore") if method_path else ""
        raw_target = method_path[1].decode("ascii", "ignore") if len(method_path) > 1 else ""
        parsed_target = urllib.parse.urlsplit(raw_target)
        path = parsed_target.path
        query = urllib.parse.parse_qs(parsed_target.query, keep_blank_values=True)
        if BROKER_LOG is not None:
            emit(BROKER_LOG, "broker_request", method=method, path=path, query_keys=sorted(query))
        length = 0
        headers: dict[str, str] = {}
        for line in lines[1:]:
            if b":" not in line:
                continue
            key, value = line.split(b":", 1)
            headers[key.decode("ascii", "ignore").lower()] = value.strip().decode("utf-8", "ignore")
        try:
            length = int(headers.get("content-length", "0"))
        except ValueError:
            length = MAX_BODY + 1
        if length < 0 or length > MAX_BODY:
            self.wfile.write(b"HTTP/1.1 413 Request Entity Too Large\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        body = self.rfile.read(length)
        allowed_paths = ("/v1/messages", "/v1/messages/count_tokens", "/v1/models", "/health")
        safe_query = not query or (path in ("/v1/messages", "/v1/messages/count_tokens") and set(query) <= {"beta"} and query.get("beta") == ["true"])
        if method not in ("GET", "POST") or path not in allowed_paths or not safe_query:
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        if method == "POST":
            try:
                request = json.loads(body)
                model = str(request.get("model", ""))
                allowed_models = {ALLOWED_MODEL, f"{ALLOWED_MODEL}[1m]"} if ALLOWED_MODEL else set()
                if len(model) > 160 or (allowed_models and model not in allowed_models):
                    raise ValueError("model not allowed")
            except (ValueError, TypeError, json.JSONDecodeError):
                self.wfile.write(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
        forward = {k: v for k, v in headers.items() if k not in ("host", "content-length", "authorization", "x-api-key")}
        if BROKER_TOKEN:
            forward["x-api-key"] = BROKER_TOKEN
            forward["authorization"] = "Bearer " + BROKER_TOKEN
        conn = http.client.HTTPConnection("127.0.0.1", 1455, timeout=180)
        try:
            conn.request(method, raw_target, body=body if method == "POST" else None, headers=forward)
            response = conn.getresponse()
            data = response.read(MAX_BODY + 1)
            status, reason = response.status, response.reason
            if len(data) > MAX_BODY:
                data, status, reason = b'{"error":"response too large"}', 502, "Bad Gateway"
            output = (f"HTTP/1.1 {status} {reason}\r\nContent-Length: {len(data)}\r\n"
                      f"Content-Type: {response.getheader('content-type', 'application/json')}\r\n"
                      "Connection: close\r\n\r\n").encode() + data
            self.wfile.write(output)
        except Exception:
            self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        finally:
            conn.close()


def _safe_relative(path: Path) -> str:
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise RuntimeError(f"unsafe artifact path: {path}")
    relative = path.as_posix()
    if relative.startswith("/") or "\\" in relative or any(ord(char) < 32 for char in relative):
        raise RuntimeError(f"unsafe artifact path: {relative}")
    return relative


def _manifest_from_files(files: list[tuple[str, bytes]]) -> list[dict[str, object]]:
    total = 0
    manifest = []
    for relative, data in files:
        if not relative or any(part.startswith(".") or part == "__pycache__" for part in Path(relative).parts) or len(data) == 0:
            continue
        if len(data) > MAX_ARTIFACT_FILE or total + len(data) > MAX_HANDOFF_TOTAL:
            raise RuntimeError("artifact handoff exceeds size limit")
        total += len(data)
        manifest.append({"path": relative, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    return manifest


def _copy_validated(files: list[tuple[str, bytes]], destination: Path, expected: set[str]) -> list[dict[str, object]]:
    normalized: list[tuple[str, bytes]] = []
    for relative, data in files:
        normalized.append((_safe_relative(Path(relative)), data))
    manifest = _manifest_from_files(normalized)
    names = {str(entry["path"]) for entry in manifest}
    missing = sorted(expected - names)
    if missing:
        raise RuntimeError(f"missing required handoff artifacts: {', '.join(missing)}")
    destination.mkdir(parents=True, exist_ok=True)
    for relative, data in normalized:
        if relative not in names:
            continue
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.is_symlink():
            raise RuntimeError(f"destination symlink rejected: {relative}")
        target.write_bytes(data)
        target.chmod(0o600)
    return manifest


def handoff(source: Path, destination: Path, source_uid: int | None = None, expected: set[str] | None = None) -> list[dict[str, object]]:
    expected = expected or set()
    files: list[tuple[str, bytes]] = []
    if source_uid is not None:
        def helper(command: str, *args: str) -> bytes:
            result = docker_run("run", "--rm", "--network=none", "--read-only", "--cap-drop", "ALL", "--cap-add", "DAC_READ_SEARCH", "--security-opt", "no-new-privileges", "--user", "0:0", "--mount", f"type=bind,src={source},dst=/src,readonly", IMAGE, "sh", "-ceu", command, "sh", *args)
            if result.returncode:
                raise RuntimeError(f"scoped artifact exchange failed ({result.returncode}): {result.stderr[-300:]}")
            return result.stdout.encode() if isinstance(result.stdout, str) else result.stdout
        def helper_text(command: str, *args: str) -> str:
            return helper(command, *args).decode("utf-8", "strict")
        listing = helper_text("find /src -xdev -type l -print -quit")
        if listing:
            raise RuntimeError("source contains symlink; refusing artifact exchange")
        special = helper_text("find /src -xdev ! -type d ! -type f ! -type l -print -quit")
        if special:
            raise RuntimeError("source contains special file; refusing artifact exchange")
        oversized = helper_text("find /src -xdev -type f -size +512k -print -quit")
        if oversized:
            raise RuntimeError(f"source artifact exceeds per-file limit: {oversized.strip()}")
        listing = helper_text("find /src -xdev -type f -printf '%P\\n'")
        for raw in listing.splitlines():
            if not raw:
                continue
            relative = _safe_relative(Path(os.fsdecode(raw)))
            encoded = helper("f=$1; cat /src/$f | base64 | tr -d '\\n'", relative)
            files.append((relative, base64.b64decode(encoded, validate=True)))
    else:
        for path in sorted(source.rglob("*")):
            if path.is_symlink():
                raise RuntimeError(f"source symlink rejected: {path}")
            if not path.is_file() or path.name.startswith("."):
                continue
            files.append((_safe_relative(path.relative_to(source)), path.read_bytes()))
    return _copy_validated(files, destination, expected)


def run_role(role: str, workspace: Path, sock: Path, shim: Path, cli: str, timeout: int, log: Path, run_id: str, project: Path, scheduler: dict[str, object]) -> None:
    if role != "planner":
        decision = feedback_admission_decision(scheduler.get("last_decision"), int(scheduler.get("active", 0)), int(scheduler["budget_mb"]))
        emit(log, "scheduler_decision", role=role, decision=decision)
        if decision["action"] != "admit":
            raise RuntimeError(f"scheduler held {role} admission: {decision['reason']}")
        scheduler["last_decision"] = decision
    model_env = [item for key, value in MODEL_ENV.items() for item in ("-e", f"{key}={value}")]
    uid = {"planner": 11001, "implementer": 11002, "tester": 11003}[role]
    name = f"e6-{run_id}-{role}"
    permission_settings = json.dumps({"permissions": {"allow": ["Bash(PYTHONPATH=/workspace/src /tmp/e6-venv/bin/python -m pytest -q -o cache_dir=/tmp/cache /workspace/tests)"]}})
    prep = "python3 -m venv /tmp/e6-venv && /tmp/e6-venv/bin/python -m pip install --no-index --find-links=/wheelhouse pytest==8.3.4" if role == "tester" else "true"
    cmd = ["sudo", "-n", "docker", "run", "--name", name, "--label", f"e6.run={run_id}", "--label", f"e6.role={role}", "-i", "--network=none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", f"{uid}:{uid}", "--memory", "768m", "--memory-swap", "768m", "--cpus", "1", "--pids-limit", "64", "--mount", f"type=bind,src={workspace},dst=/workspace", "--mount", f"type=bind,src={cli},dst=/usr/local/bin/claude,readonly", "--mount", f"type=bind,src={sock},dst=/broker.sock", "--mount", f"type=bind,src={shim},dst=/broker.py,readonly", "--mount", f"type=bind,src={WHEELHOUSE},dst=/wheelhouse,readonly", "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=64m,mode=1777", "--tmpfs", "/home/agent:rw,exec,nosuid,nodev,size=16m,mode=1777", "-e", "HOME=/home/agent", "-e", "PATH=/usr/local/bin:/usr/bin:/bin", "-e", "ANTHROPIC_BASE_URL=http://127.0.0.1:1455", "-e", "ANTHROPIC_AUTH_TOKEN=broker-placeholder", *model_env, IMAGE, "sh", "-ceu", f"({prep}) && (python3 /broker.py >/tmp/broker.log 2>&1 &) && exec claude --print --output-format text --permission-mode acceptEdits --permission-prompts none --settings \"$1\"", "sh", permission_settings]
    instruction = {"planner": "Inspect task and write PLAN.md only with design and tests.", "implementer": "Implement a small add(a, b) Python package under src/addpkg/ and tests under tests/. Create pyproject.toml and RESULT.md. Use src/addpkg/__init__.py and src/addpkg/core.py; tests must import from addpkg. Do not put source files outside src/.", "tester": "Read PLAN.md, RESULT.md, source and tests. Run exactly: PYTHONPATH=/workspace/src /tmp/e6-venv/bin/python -m pytest -q -o cache_dir=/tmp/cache /workspace/tests. Record exact command, output, and exit status in REVIEW.md. Do not create the venv or install packages; the orchestrator prepares it. The scoped Bash permission allows only this pytest invocation."}[role]
    prompt = f"You are the {role} agent. {instruction} Work only in this workspace. Implement a small Python add(a, b) package with tests. The shared read-only wheelhouse is mounted at /wheelhouse. For tests, create a venv under /tmp and install pytest with --no-index --find-links=/wheelhouse."
    start = time.time()
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={"PATH": "/usr/bin:/bin", "HOME": "/home/agent", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TERM": "dumb"})
    samples: list[dict[str, object]] = []
    stop = threading.Event()
    def monitor() -> None:
        while not stop.is_set():
            samples.append(container_sample(name))
            stop.wait(0.2)
    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    timed_out = False
    try:
        output, error = process.communicate(prompt.encode(), timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        output, error = process.communicate()
    finally:
        stop.set(); thread.join(2)
        state = docker_run("inspect", "--format", "{{json .State}}", name, timeout=10)
        final_cgroup = cgroup_sample(name)
        cleanup = docker_run("rm", "-f", name, timeout=20)
    stderr = error.decode(errors="replace")[-3000:]
    if cleanup.returncode:
        raise RuntimeError(f"failed to remove role container {name}: {cleanup.stderr[-500:].decode(errors='replace')}")
    emit(log, "agent_finished", role=role, container=name, exit_code=process.returncode, timed_out=timed_out, elapsed_seconds=time.time() - start, stdout=output.decode(errors="replace")[-65536:], stderr=stderr, resource_samples=samples, final_state=state.stdout.strip() if not state.returncode else None, final_cgroup=final_cgroup, cleanup_exit_code=cleanup.returncode, cleanup_readback=not docker_run("inspect", name, timeout=10).returncode)
    if process.returncode or timed_out:
        raise RuntimeError(f"sandboxed {role} returned {process.returncode}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=150)
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    global BROKER_LOG
    log = args.output / "events.jsonl"
    BROKER_LOG = log
    private = args.output / "private"
    private.mkdir(mode=0o700)
    roles = {role: private / role for role in ROLES}
    run_id = args.output.name.replace("/", "-")[-24:]
    global BROKER_TOKEN, BROKER_EXPIRES, BROKER_REQUESTS, ALLOWED_MODEL, MODEL_ENV
    try:
        configured = json.loads(SETTINGS.read_text(encoding="utf-8")).get("env", {})
        BROKER_TOKEN = configured.get("ANTHROPIC_AUTH_TOKEN", "")
        base = configured.get("ANTHROPIC_BASE_URL", "")
        parsed = urllib.parse.urlsplit(base)
        ALLOWED_MODEL = configured.get("ANTHROPIC_DEFAULT_SONNET_MODEL", "")
        MODEL_ENV = {key: value for key, value in configured.items() if key.startswith("ANTHROPIC_DEFAULT_")}
        if not BROKER_TOKEN or parsed.hostname not in ("127.0.0.1", "localhost") or parsed.port != 1455:
            raise RuntimeError("safe host settings metadata check failed")
        emit(log, "credential_metadata", settings_path=str(SETTINGS), token_present=True, base_url_host=parsed.hostname, base_url_port=parsed.port, token_value="redacted")
    except Exception as exc:
        emit(log, "run_failed", error=f"cannot safely load host settings: {type(exc).__name__}")
        return 1
    BROKER_EXPIRES, BROKER_REQUESTS = time.monotonic() + BROKER_DEADLINE, 0
    for path in roles.values(): path.mkdir(mode=0o700)
    project = private / "project"; project.mkdir(mode=0o700)
    shim = private / "broker.py"; shim.write_text(SHIM, encoding="utf-8")
    sock = args.output / "broker.sock"
    scheduler = {"budget_mb": 768, "active": 0, "last_decision": None}
    emit(log, "run_started", roles=list(ROLES), scheduler={"policy": "live host cgroup feedback with hard serialized role dependency", "max_active": 1, "memory_limit_mb": 768, "cpus": 1, "pids": 64, "feedback_budget_mb": scheduler["budget_mb"]}, shared_resource={"path": str(WHEELHOUSE), "consumer_mount": "read-only"}, broker={"socket": "private per-run Unix socket", "allowed_paths": ["/v1/messages", "/v1/messages/count_tokens", "/v1/models", "/health"], "max_body_bytes": MAX_BODY, "max_requests": MAX_REQUESTS, "credential": "trusted process only; not mounted or logged"})
    try:
        cli = shutil.which("claude")
        if not cli: raise RuntimeError("Claude CLI unavailable")
        role_socket_dir = Path(f"/tmp/e6-{run_id[:10]}")
        role_socket_dir.mkdir(mode=0o700, exist_ok=False)
        try:
            for index, role in enumerate(ROLES):
                if index:
                    previous = ROLES[index - 1]
                    required = {"planner": {"PLAN.md"}, "implementer": set()}[previous]
                    manifest = handoff(roles[previous], roles[role], {"planner": 11001, "implementer": 11002}[previous], required)
                    if previous == "implementer" and not any(str(item["path"]).endswith(".py") and not str(item["path"]).startswith("tests/") for item in manifest):
                        raise RuntimeError("implementer handoff has no non-test Python source files")
                    if previous == "implementer" and not any(str(item["path"]).startswith("tests/") and str(item["path"]).endswith(".py") for item in manifest):
                        raise RuntimeError("implementer handoff has no test files")
                    emit(log, "artifact_handoff", from_role=previous, to_role=role, manifest=manifest)
                uid = {"planner": 11001, "implementer": 11002, "tester": 11003}[role]
                host_chown(roles[role], uid)
                role_sock = role_socket_dir / f"{role}.sock"
                role_server = Broker(str(role_sock), Handler)
                host_chown(role_sock, 0, uid)
                host_chmod(role_sock, "0660")
                threading.Thread(target=role_server.serve_forever, daemon=True).start()
                try:
                    run_role(role, roles[role], role_sock, shim, cli, args.timeout, log, run_id, project, scheduler)
                    host_chown(roles[role], os.getuid(), os.getgid())
                finally:
                    role_server.shutdown(); role_server.server_close(); role_sock.unlink(missing_ok=True)
            tester_manifest = handoff(roles["tester"], project, 11003, expected={"REVIEW.md", "pyproject.toml"})
            required_project = {"REVIEW.md", "pyproject.toml"}
            missing = required_project - {str(item["path"]) for item in tester_manifest}
            if missing or not any(str(item["path"]).startswith("src/") and str(item["path"]).endswith(".py") for item in tester_manifest) or not any(str(item["path"]).startswith("tests/") and str(item["path"]).endswith(".py") for item in tester_manifest):
                raise RuntimeError(f"final project artifact assertion failed; missing={sorted(missing)}")
            for entry in tester_manifest:
                path = project / str(entry["path"])
                if path.stat().st_size != entry["size"] or hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                    raise RuntimeError(f"promoted artifact verification failed: {entry['path']}")
            emit(log, "artifact_handoff", from_role="tester", to_role="final_project", manifest=tester_manifest)
            host_chmod_tree(project)
            result = docker_run("run", "--rm", "--network=none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", f"{os.getuid()}:{os.getgid()}", "--mount", f"type=bind,src={project},dst=/project,readonly", IMAGE, "sh", "-ceu", "test -d /project/src -a -d /project/tests -a -f /project/pyproject.toml")
            if result.returncode:
                raise RuntimeError(f"final project structure verification failed: {result.stderr[-500:]}")
            test = ["run", "--name", f"e6-{run_id}-final", "--rm", "--network=none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "21001:21001", "--memory", "256m", "--memory-swap", "256m", "--cpus", "1", "--pids-limit", "64", "--mount", f"type=bind,src={project/'src'},dst=/src,readonly", "--mount", f"type=bind,src={project/'tests'},dst=/tests,readonly", "--mount", f"type=bind,src={WHEELHOUSE},dst=/wheelhouse,readonly", "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=64m", "-e", "HOME=/tmp", IMAGE, "sh", "-ceu", "export PYTHONPATH=/src && python -m venv /tmp/v && /tmp/v/bin/python -m pip install --no-index --find-links=/wheelhouse pytest==8.3.4 && /tmp/v/bin/python -m pytest -q -o cache_dir=/tmp/cache /tests"]
            result = docker_run(*test, timeout=90)
            emit(log, "final_container_test", exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr[-3000:])
            if result.returncode: raise RuntimeError("final correctness test failed")
            hashes = {path.relative_to(project).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in project.rglob("*") if path.is_file()}
            summary = {"passed": True, "roles": list(ROLES), "final_test": "passed", "artifact_sha256": hashes, "evidence": str(log), "sandbox": "Docker network=none, read-only rootfs, cap-drop ALL, no-new-privileges", "scheduler": "one role admitted at a time with container PID/RSS samples"}
            (args.output / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            emit(log, "run_finished", **summary); print(json.dumps(summary, sort_keys=True)); return 0
        except Exception as exc:
            emit(log, "run_failed", error=f"{type(exc).__name__}: {exc}")
            (args.output / "summary.json").write_text(json.dumps({"passed": False, "error": str(exc), "evidence": str(log)}, indent=2) + "\n", encoding="utf-8")
            return 1
    finally:
        for role in ROLES:
            (role_socket_dir / f"{role}.sock").unlink(missing_ok=True)
        role_socket_dir.rmdir()


if __name__ == "__main__":
    raise SystemExit(main())
