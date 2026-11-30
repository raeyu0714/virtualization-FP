#!/usr/bin/env python3
"""Run a real parallel four-role development demo using the verified E6 broker."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import e6_broker_run as base

ROLES = ("planner", "core_implementer", "test_writer", "integrator")
UIDS = {"planner": 11001, "core_implementer": 11002, "test_writer": 11003, "integrator": 11004}
IMAGE = base.IMAGE
WHEELHOUSE = base.WHEELHOUSE


def emit(log: Path, event: str, **fields: object) -> None:
    base.emit(log, event, **fields)


def docker_run(*args: str, timeout: float | None = None):
    return base.docker_run(*args, timeout=timeout)


def role_container(role: str, workspace: Path, sock: Path, shim: Path, cli: str, run_id: str, prompt: str, log: Path, timeout: int, repo: Path | None = None, barrier: Path | None = None, sync_dir: Path | None = None) -> dict[str, object]:
    uid = UIDS[role]
    name = f"e6-{run_id}-{role}"
    settings = json.dumps({"permissions": {"allow": ["Bash"]}})
    mounts = ["--mount", f"type=bind,src={workspace},dst=/workspace", "--mount", f"type=bind,src={cli},dst=/usr/local/bin/claude,readonly", "--mount", f"type=bind,src={sock},dst=/broker.sock", "--mount", f"type=bind,src={shim},dst=/broker.py,readonly", "--mount", f"type=bind,src={WHEELHOUSE},dst=/wheelhouse,readonly"]
    if repo is not None:
        mounts.extend(["--mount", f"type=bind,src={repo},dst=/repo,readonly", "--mount", f"type=bind,src={repo.parent / 'requests-wheels'},dst=/repo-wheels,readonly"])
    if sync_dir is not None:
        mounts.extend(["--mount", f"type=bind,src={sync_dir},dst=/sync"])
    role_venv = "/tmp/core-venv" if role == "core_implementer" else "/tmp/test-venv"
    setup = "true"
    if role in ("core_implementer", "test_writer"):
        gate = f"{role_venv}/bin/python.real"
        setup = f"python3 -m venv {role_venv} && {role_venv}/bin/python -m pip install --no-index --find-links=/wheelhouse --find-links=/repo-wheels pytest urllib3 idna certifi charset_normalizer && mv {role_venv}/bin/python {gate} && printf '%s\\n' '#!/bin/sh' 'case \"$*\" in *\"-m pytest\"*) touch /sync/{role}.pytest.ready; while [ ! -e /sync/{role}.pytest.go ]; do sleep 0.05; done;; esac' 'exec {gate} \"$@\"' > {role_venv}/bin/python && chmod 755 {role_venv}/bin/python"
    cmd = ["sudo", "-n", "docker", "run", "--name", name, "--label", f"e6.run={run_id}", "--label", f"e6.role={role}", "-i", "--network=none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", f"{uid}:{uid}", "--workdir", "/workspace", "--memory", "768m", "--memory-swap", "768m", "--cpus", "1", "--pids-limit", "64", *mounts, "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=64m,mode=1777", "--tmpfs", "/home/agent:rw,exec,nosuid,nodev,size=16m,mode=1777", "-e", "HOME=/home/agent", "-e", "PATH=/usr/local/bin:/usr/bin:/bin", "-e", "ANTHROPIC_BASE_URL=http://127.0.0.1:1455", "-e", "ANTHROPIC_AUTH_TOKEN=broker-placeholder", *[item for k, v in base.MODEL_ENV.items() for item in ("-e", f"{k}={v}")], IMAGE, "sh", "-ceu", f"{setup} >/tmp/dependency-setup.log 2>&1 && (python3 /broker.py >/tmp/broker.log 2>&1 &) && exec claude --print --verbose --output-format stream-json --permission-mode acceptEdits --permission-prompts none --settings \"$1\"", "sh", settings]
    if role in ("core_implementer", "test_writer"):
        if barrier is None:
            raise ValueError("parallel role requires a synchronization barrier")
        barrier.wait(timeout=timeout)
    start = time.time()
    emit(log, "development_operation_started", role=role, container=name, started_at=start, operation="claude_model_tool_session", workspace=str(workspace), uid=uid)
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={"PATH": "/usr/bin:/bin", "HOME": "/home/agent", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "TERM": "dumb"})
    samples: list[dict[str, object]] = []
    tool_state: dict[str, float] = {}
    command_state: dict[str, str] = {}
    tool_lock = threading.Lock()
    output_chunks: list[bytes] = []
    error_chunks: list[bytes] = []
    raw_stream = log.parent / f"{role}.stream.jsonl"
    raw_stream_handle = raw_stream.open("wb")

    def redact(value: object) -> object:
        if isinstance(value, str):
            secret = getattr(base, "BROKER_TOKEN", "")
            if secret:
                value = value.replace(secret, "[REDACTED]")
            return value
        if isinstance(value, list):
            return [redact(item) for item in value]
        if isinstance(value, dict):
            return {str(key): ("[REDACTED]" if any(word in str(key).lower() for word in ("token", "authorization", "secret", "api_key")) else redact(item)) for key, item in value.items()}
        return value
    def read_stdout() -> None:
        for raw in iter(process.stdout.readline, b""):
            try:
                stream_event = json.loads(raw)
                safe_event = redact(stream_event)
                raw_stream_handle.write((json.dumps(safe_event, sort_keys=True) + "\n").encode())
                raw_stream_handle.flush()
            except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
                # Keep the stream complete while ensuring malformed lines cannot expose credentials.
                safe_raw = raw
                secret = getattr(base, "BROKER_TOKEN", "")
                if secret:
                    safe_raw = safe_raw.replace(secret.encode(), b"[REDACTED]")
                raw_stream_handle.write(safe_raw)
                raw_stream_handle.flush()
            output_chunks.append(raw)
            try:
                event = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            message = event.get("message") if isinstance(event, dict) else None
            content = message.get("content", []) if isinstance(message, dict) else []
            if not isinstance(content, list):
                continue
            for block in content:
                if not isinstance(block, dict):
                    continue
                block_type = block.get("type")
                tool_id = block.get("id") or block.get("tool_use_id")
                if block_type == "tool_use" and tool_id:
                    now = time.time()
                    with tool_lock:
                        tool_state[str(tool_id)] = now
                        if block.get("name") == "Bash" and isinstance(block.get("input"), dict):
                            command_state[str(tool_id)] = str(block["input"].get("command", ""))
                    emit(log, "development_tool_started", role=role, container=name,
                         tool_id=str(tool_id), tool_name=block.get("name"),
                         tool_input=redact(block.get("input")), started_at=now,
                         source="claude_stream_json_tool_use")
                elif event.get("type") == "user" and tool_id:
                    now = time.time()
                    with tool_lock:
                        started = tool_state.pop(str(tool_id), None)
                        command = command_state.pop(str(tool_id), None)
                    emit(log, "development_tool_finished", role=role, container=name,
                         tool_id=str(tool_id), tool_name=block.get("name"), ended_at=now,
                         started_at=started, elapsed_seconds=now-started if started else None,
                         result_content=redact(block.get("content")), is_error=bool(block.get("is_error")),
                         source="claude_stream_json_tool_result")
                    if command is not None:
                        emit(log, "development_command_interval", role=role, container=name,
                             tool_id=str(tool_id), started_at=started, ended_at=now,
                             elapsed_seconds=now-started if started else None, command=redact(command),
                             result_content=redact(block.get("content")), is_error=bool(block.get("is_error")))
    def read_stderr() -> None:
        for raw in iter(process.stderr.readline, b""):
            error_chunks.append(raw)
    def monitor() -> None:
        while not stop.is_set():
            samples.append(base.container_sample(name))
            stop.wait(0.2)
    stdout_thread = threading.Thread(target=read_stdout, daemon=True)
    stderr_thread = threading.Thread(target=read_stderr, daemon=True)
    stop = threading.Event()
    stdout_thread.start(); stderr_thread.start()
    monitor_thread = threading.Thread(target=monitor, daemon=True); monitor_thread.start()
    timed_out = False
    try:
        process.stdin.write(prompt.encode())
        process.stdin.close()
        # Tester analysis can be slower than core analysis; retain the shared bounded default
        # for ordinary roles while giving the substantive core role a longer wall-clock budget.
        role_timeout = max(timeout, 360) if role == "core_implementer" else timeout
        process.wait(timeout=role_timeout)
    except subprocess.TimeoutExpired:
        timed_out = True; process.kill(); process.wait()
    finally:
        stdout_thread.join(10); stderr_thread.join(10); raw_stream_handle.close()
        stop.set(); monitor_thread.join(2)
        state = docker_run("inspect", "--format", "{{json .State}}", name, timeout=10)
        final_cgroup = base.cgroup_sample(name)
        cleanup = docker_run("rm", "-f", name, timeout=20)
    end = time.time()
    output = b"".join(output_chunks)
    error = b"".join(error_chunks)
    record = {"role": role, "container": name, "uid": uid, "exit_code": process.returncode, "timed_out": timed_out, "started_at": start, "ended_at": end, "elapsed_seconds": end-start, "stdout": output.decode(errors="replace")[-65536:], "stderr": error.decode(errors="replace")[-3000:], "resource_samples": samples, "final_state": state.stdout.strip() if not state.returncode else None, "final_cgroup": final_cgroup, "cleanup_exit_code": cleanup.returncode, "cleanup_readback": not docker_run("inspect", name, timeout=10).returncode}
    emit(log, "raw_stream_capture", role=role, path=str(raw_stream), sha256=hashlib.sha256(output).hexdigest(), bytes=len(output))
    emit(log, "development_operation_finished", **record)
    if process.returncode or timed_out or cleanup.returncode:
        raise RuntimeError(f"{role} failed: exit={process.returncode} timeout={timed_out} cleanup={cleanup.returncode}")
    return record


def make_server(sock: Path, role: str):
    class RoleHandler(base.Handler):
        def handle(self) -> None:
            original = base.emit
            def role_emit(log: Path, event: str, **fields: object) -> None:
                fields.setdefault("role", role)
                original(log, event, **fields)
            base.emit = role_emit
            try:
                super().handle()
            finally:
                base.emit = original
    return base.Broker(str(sock), RoleHandler)


def main() -> int:
    parser = argparse.ArgumentParser(); parser.add_argument("--output", type=Path, required=True); parser.add_argument("--timeout", type=int, default=240)
    args = parser.parse_args(); args.output = args.output.resolve(); args.output.mkdir(parents=True, exist_ok=False)
    log = args.output / "events.jsonl"; base.BROKER_LOG = log
    private = args.output / "private"; private.mkdir(mode=0o700)
    repo = Path('/workspace/projects/agent-resource-sandbox/.goal/e6-independent-v1/inputs/requests').resolve()
    if not (repo / "pyproject.toml").is_file():
        raise RuntimeError(f"missing public repository input: {repo}")
    barrier = args.output / "parallel-ready"; barrier.touch(mode=0o600)
    sync_dir = args.output / "parallel-sync"; sync_dir.mkdir(mode=0o777); sync_dir.chmod(0o777)
    workspaces = {role: private / role for role in ROLES}; [p.mkdir(mode=0o700) for p in workspaces.values()]
    project = private / "project"; project.mkdir(mode=0o700)
    run_id = args.output.name.replace("/", "-")[-24:]
    try:
        configured = json.loads(base.SETTINGS.read_text()).get("env", {}); base.BROKER_TOKEN = configured.get("ANTHROPIC_AUTH_TOKEN", ""); parsed = __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit(configured.get("ANTHROPIC_BASE_URL", "")); base.ALLOWED_MODEL = configured.get("ANTHROPIC_DEFAULT_SONNET_MODEL", ""); base.MODEL_ENV = {k:v for k,v in configured.items() if k.startswith("ANTHROPIC_DEFAULT_")}
        if not base.BROKER_TOKEN or parsed.hostname not in ("127.0.0.1", "localhost") or parsed.port != 1455: raise RuntimeError("safe broker settings check failed")
        base.BROKER_EXPIRES = time.monotonic() + base.BROKER_DEADLINE; base.BROKER_REQUESTS = 0
        emit(log, "credential_metadata", settings_path=str(base.SETTINGS), token_present=True, token_value="redacted", base_url_host=parsed.hostname, base_url_port=parsed.port)
        cli = shutil.which("claude");
        if not cli: raise RuntimeError("Claude CLI unavailable")
        shim = private / "broker.py"; shim.write_text(base.SHIM)
        socket_dir = Path(f"/tmp/e6-{run_id[:10]}-parallel"); socket_dir.mkdir(mode=0o700, exist_ok=False)
        emit(log, "run_started", roles=list(ROLES), parallel_roles=["core_implementer","test_writer"], scheduler={"policy":"hard reservations plus live cgroup monitoring","max_active":2,"memory_limit_mb":768,"cpus":1,"pids":64}, shared_resource={"path":str(WHEELHOUSE),"consumer_mount":"read-only"}, public_repository={"path":str(repo),"consumer_mount":"read-only","remote":"https://github.com/psf/requests.git","commit":subprocess.run(["git","-C",str(repo),"rev-parse","HEAD"],capture_output=True,text=True,check=True).stdout.strip()}, broker={"credential":"trusted process only; not logged or mounted"})
        # Planner is a real model prerequisite; its plan is then copied into both private workspaces.
        planner_sock = socket_dir / "planner.sock"; base.host_chown(workspaces["planner"], UIDS["planner"]); planner_server = make_server(planner_sock, "planner"); base.host_chown(planner_sock, 0, UIDS["planner"]); base.host_chmod(planner_sock, "0660"); threading.Thread(target=planner_server.serve_forever, daemon=True).start()
        try: role_container("planner", workspaces["planner"], planner_sock, shim, cli, run_id, "Design a tiny Python package named addpkg. The task is to implement add(a,b) that returns the sum of two numbers, with an independent pytest test module. Write PLAN.md describing source module src/addpkg/core.py, package export src/addpkg/__init__.py, and test module tests/test_add.py, including positive, negative, and zero cases. Do not implement code.", log, args.timeout)
        finally: planner_server.shutdown(); planner_server.server_close(); planner_sock.unlink(missing_ok=True)
        base.host_chown(workspaces["planner"], UIDS["planner"]); base.handoff(workspaces["planner"], workspaces["core_implementer"], UIDS["planner"], {"PLAN.md"}); base.handoff(workspaces["planner"], workspaces["test_writer"], UIDS["planner"], {"PLAN.md"})
        emit(log, "artifact_handoff", from_role="planner", to_roles=["core_implementer", "test_writer"], manifest=["PLAN.md"], controlled=True)
        for role in ("core_implementer", "test_writer"): base.host_chown(workspaces[role], UIDS[role])
        specs = {"core_implementer":"Implement `add(a, b)` in `src/addpkg/core.py` and export it from `src/addpkg/__init__.py`; add focused tests in your private workspace that cover positive, negative, zero, integers and decimals. Use Bash only and keep all artifacts in this workspace. `/repo` is a read-only Requests source repository; run `PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX=/tmp/core-cache PYTHONPATH=/repo/src /tmp/core-venv/bin/python -m pytest -q -o cache_dir=/tmp/core-cache /repo/tests/test_structures.py /repo/tests/test_hooks.py /repo/tests/test_packages.py` to contribute the project's substantive implementation/verification work. Then create ANALYSIS.md explaining the implementation, exact focused test outcome, and a short request/session/adapter flow note from sessions.py and adapters.py. Keep commands/results concise; do not run git or inspect unrelated files.","test_writer":"In your separate workspace, independently implement a useful pytest suite in `tests/test_add.py` for the `add(a, b)` contract: positive/negative/zero values, decimals, large integers, and invalid types if the intended contract rejects them. Use Bash only and keep all files here. `/repo` is read-only Requests source; perform substantive test work by running `PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX=/tmp/test-cache PYTHONPATH=/repo/src /tmp/test-venv/bin/python -m pytest -q -o cache_dir=/tmp/test-cache /repo/tests/test_structures.py /repo/tests/test_utils.py` and ensure it succeeds. Create TEST_ANALYSIS.md with the authored test cases and exact pytest outcomes. Do not run git or inspect unrelated files."}

        specs['test_writer'] += ' Do not execute your authored addpkg suite yet: implementation will be delivered later by the authorized artifact broker. Only run the specified Requests tests; leave tests/test_add.py for the broker-mediated validation.'
        records: dict[str, object] = {}; errors: list[Exception] = []; lock = threading.Lock()
        parallel_barrier = threading.Barrier(2)
        def run_parallel(role: str) -> None:
            try:
                sock = socket_dir / f"{role}.sock"; server = make_server(sock, role); base.host_chown(sock, 0, UIDS[role]); base.host_chmod(sock, "0660"); threading.Thread(target=server.serve_forever, daemon=True).start()
                try: rec=role_container(role, workspaces[role], sock, shim, cli, run_id, specs[role], log, args.timeout, repo=repo, barrier=parallel_barrier, sync_dir=sync_dir); records[role]=rec
                finally: server.shutdown(); server.server_close(); sock.unlink(missing_ok=True)
            except Exception as exc:
                with lock: errors.append(exc)
        threads=[threading.Thread(target=run_parallel,args=(role,),daemon=True) for role in ("core_implementer","test_writer")]
        for t in threads: t.start()
        ready_deadline = time.time() + args.timeout
        while time.time() < ready_deadline and not all((sync_dir / f"{role}.pytest.ready").exists() for role in ("core_implementer", "test_writer")):
            time.sleep(0.05)
        if not all((sync_dir / f"{role}.pytest.ready").exists() for role in ("core_implementer", "test_writer")):
            for role in ("core_implementer", "test_writer"):
                (sync_dir / f"{role}.pytest.go").touch()
            for t in threads: t.join(timeout=30)
            raise RuntimeError("parallel substantive command gate did not open")
        for role in ("core_implementer", "test_writer"):
            (sync_dir / f"{role}.pytest.go").touch()
        for t in threads: t.join()
        if errors: raise errors[0]
        starts = {}
        for role in ("core_implementer", "test_writer"):
            intervals = [e for e in (json.loads(line) for line in log.read_text().splitlines()) if e.get("event") == "development_command_interval" and e.get("role") == role and "-m pytest" in str(e.get("command", "")) and not e.get("is_error")]
            if not intervals:
                raise RuntimeError(f"{role} did not execute a successful pytest command")
            starts[role] = intervals[0]["started_at"]
        emit(log, "substantive_pytest_start_barrier", roles=["core_implementer", "test_writer"], observed_command_intervals=starts, released_at=time.time(), method="both venv python launchers blocked immediately before pytest execution")

        emit(log, "parallel_overlap", roles=["core_implementer","test_writer"], intervals={r:{k:records[r][k] for k in ("started_at","ended_at")} for r in records})
        base.host_chown(workspaces["core_implementer"], UIDS["core_implementer"]); base.host_chown(workspaces["test_writer"], UIDS["test_writer"])
        from scoped_handoff import transfer, EXACT
        implementation_manifest = transfer(workspaces['core_implementer'], workspaces['test_writer'], required=EXACT, allowed=EXACT, target_uid=UIDS['test_writer'], target_gid=UIDS['test_writer'])
        emit(log, 'artifact_handoff', from_role='core_implementer', to_role='test_writer', manifest=implementation_manifest, controlled=True)
        base.host_chown(workspaces['test_writer'], UIDS['test_writer'])
        tw = workspaces['test_writer']
        validation = docker_run('run','--rm','--network=none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user',f"{UIDS['test_writer']}:{UIDS['test_writer']}",'--memory','256m','--memory-swap','256m','--cpus','1','--pids-limit','64','--mount',f'type=bind,src={tw},dst=/work,readonly','--mount',f'type=bind,src={WHEELHOUSE},dst=/wheelhouse,readonly','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=64m','-e','HOME=/tmp',IMAGE,'sh','-ceu','export PYTHONPATH=/work/src; python -m venv /tmp/v; /tmp/v/bin/python -m pip install --no-index --find-links=/wheelhouse pytest==8.3.4; /tmp/v/bin/python -m pytest -q -o cache_dir=/tmp/cache /work/tests/test_add.py',timeout=90)
        emit(log,'test_writer_authorized_implementation_test',exit_code=validation.returncode,stdout=validation.stdout,stderr=validation.stderr[-3000:])
        if validation.returncode: raise RuntimeError('test-writer full suite failed after authorized handoff')
        handoff_sources = {}
        for role, artifact in (("core_implementer", "ANALYSIS.md"), ("test_writer", "TEST_ANALYSIS.md")):
            target = workspaces[role] / artifact
            try:
                present = target.is_file()
            except OSError:
                present = False
            source = workspaces[role]
            if not present:
                recovery = args.output / "recovered" / role
                base.handoff(workspaces[role], recovery, UIDS[role], {artifact})
                source = recovery
                emit(log, "artifact_recovered", role=role, source=str(artifact), destination=str(recovery / artifact), sha256=hashlib.sha256((recovery / artifact).read_bytes()).hexdigest())
            handoff_sources[role] = source
        if not barrier.exists(): raise RuntimeError("parallel barrier disappeared")
        emit(log,"source_repository_handoff",source=str(repo),read_only=True,roles=["core_implementer","test_writer"],commit=subprocess.run(["git","-C",str(repo),"rev-parse","HEAD"],capture_output=True,text=True,check=True).stdout.strip())
        base.handoff(handoff_sources["core_implementer"], workspaces["integrator"], UIDS["core_implementer"], {"ANALYSIS.md"})
        base.handoff(handoff_sources["test_writer"], workspaces["integrator"], UIDS["test_writer"], {"TEST_ANALYSIS.md"})
        emit(log, "artifact_handoff", from_roles=["core_implementer","test_writer"], to_role="integrator", controlled=True)
        base.host_chown(workspaces["integrator"], UIDS["integrator"])
        integration_prompt = "Review ANALYSIS.md and TEST_ANALYSIS.md from the two roles. Create a final small addpkg project with src/addpkg/core.py exporting add(a,b), src/addpkg/__init__.py, and tests/test_add.py covering positive, negative, and zero values; create pyproject.toml and REVIEW.md summarizing the Requests analysis and exact role test outcomes. Do not modify /repo or run extra source audits. The final independent project test will run only this addpkg project from immutable handoff artifacts. Keep each artifact concise and ensure every required file exists."
        integ_sock=socket_dir/"integrator.sock"; integ_server=make_server(integ_sock,"integrator"); base.host_chown(integ_sock,0,UIDS["integrator"]); base.host_chmod(integ_sock,"0660"); threading.Thread(target=integ_server.serve_forever,daemon=True).start()
        try: role_container("integrator",workspaces["integrator"],integ_sock,shim,cli,run_id,integration_prompt,log,args.timeout)
        finally: integ_server.shutdown(); integ_server.server_close(); integ_sock.unlink(missing_ok=True)
        integration_source = args.output / "recovered" / "integrator"
        base.handoff(workspaces["integrator"], integration_source, UIDS["integrator"], {"REVIEW.md", "pyproject.toml", "src/addpkg/core.py", "src/addpkg/__init__.py", "tests/test_add.py"})
        manifest=base.handoff(integration_source,project,expected={"REVIEW.md","pyproject.toml", "src/addpkg/core.py", "src/addpkg/__init__.py", "tests/test_add.py"}); base.host_chmod_tree(project)
        try:
            source_tests_present = (project / "src/addpkg/core.py").is_file() and (project / "tests/test_add.py").is_file()
        except OSError:
            source_tests_present = False
        if not source_tests_present:
            recovery = args.output / "recovered" / "integrator-project"
            base.handoff(workspaces["integrator"], recovery, UIDS["integrator"], {"src/addpkg/core.py", "tests/test_add.py"})
            for subdir in ("src", "tests"):
                shutil.copytree(recovery / subdir, project / subdir, dirs_exist_ok=True)
            base.host_chmod_tree(project)
        final=docker_run("run","--rm","--network=none","--read-only","--cap-drop","ALL","--security-opt","no-new-privileges","--user","21001:21001","--memory","256m","--memory-swap","256m","--cpus","1","--pids-limit","64","--mount",f"type=bind,src={project/'src'},dst=/src,readonly","--mount",f"type=bind,src={project/'tests'},dst=/tests,readonly","--mount",f"type=bind,src={WHEELHOUSE},dst=/wheelhouse,readonly","--tmpfs","/tmp:rw,exec,nosuid,nodev,size=64m","-e","HOME=/tmp",IMAGE,"sh","-ceu","export PYTHONPATH=/src && python -m venv /tmp/v && /tmp/v/bin/python -m pip install --no-index --find-links=/wheelhouse pytest==8.3.4 && /tmp/v/bin/python -m pytest -q -o cache_dir=/tmp/cache /tests" ,timeout=90)
        emit(log,"artifact_handoff",from_role="integrator",to_role="final_project",manifest=manifest); emit(log,"final_container_test",exit_code=final.returncode,stdout=final.stdout,stderr=final.stderr[-3000:])
        if final.returncode: raise RuntimeError("independent final test failed")
        hashes={p.relative_to(project).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in project.rglob("*") if p.is_file()}; summary={"passed":True,"roles":list(ROLES),"parallel_roles":["core_implementer","test_writer"],"final_test":"passed","artifact_sha256":hashes,"evidence":str(log),"sandbox":"Docker network=none, read-only rootfs, cap-drop ALL, no-new-privileges","scheduler":"two parallel development reservations with cgroup monitoring"}; (args.output/"summary.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n"); emit(log,"run_finished",**summary); print(json.dumps(summary,sort_keys=True)); return 0
    except Exception as exc:
        emit(log,"run_failed",error=f"{type(exc).__name__}: {exc}"); (args.output/"summary.json").write_text(json.dumps({"passed":False,"error":str(exc),"evidence":str(log)},indent=2)+"\n"); return 1
    finally:
        if 'socket_dir' in locals():
            for p in socket_dir.glob("*.sock"): p.unlink(missing_ok=True)
            socket_dir.rmdir()

if __name__ == "__main__": raise SystemExit(main())
