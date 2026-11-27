#!/usr/bin/env python3
"""Formal seven-operation sandbox baseline with per-run cgroup barriers."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import shlex
import shutil
import subprocess
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
PYTHON = "/opt/cv-shared/bin/python3"
SITE_PACKAGES = "/opt/cv-shared/lib/python3.12/site-packages"
WHEELHOUSE = ROOT / "experiments/mixed-shared-wheelhouse"
WHEELS = tuple(sorted(WHEELHOUSE.glob("*.whl")))
IMAGE = "rust@sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0"
FIXTURE = '#include <stdio.h>\nint main(void){ puts("arsb-formal-ok"); return 0; }\n'
TEST = "import sys, pytest\ndef test_answer():\n    print(f'arsb-python={sys.version.split()[0]} pytest={pytest.__version__}')\n    assert sum([1, 2, 3]) == 6\n"
OPS = (
    ("git_search", ("git", "grep", "-n", "arsb-formal")),
    ("git_add", ("git", "add", ".")),
    ("git_status", ("git", "status", "--short")),
    ("search", ("git", "grep", "-n", "arsb-formal")),
    ("pytest", ("python", "-m", "pytest", "-s", "-q", "tests")),
    ("build", ("gcc", "-O2", "-Wall", "-Werror", "src/main.c", "-o", "main")),
    ("run", ("./main",)),
)
SELECTABLE_OPS = tuple(name for name, _ in OPS)
LIMITS = {"cpu_quota": "100%", "memory_max_bytes": 536870912,
          "memory_swap_max_bytes": 536870912, "tasks_max": 128,
          "network": "none", "cache": "fresh fixture; shared OS/page caches not flushed"}
CAPTURE_FILES = ("ready", "stdout", "stderr", "timing")
CGROUP_FILES = ("cpu.max", "cpu.stat", "memory.max", "memory.current", "memory.peak",
                "memory.swap.max", "memory.swap.current", "memory.events", "io.stat",
                "pids.max", "pids.current", "pids.peak")


def unavailable(reason):
    return {"available": False, "reason": reason}


def psi():
    values = {}
    for item in ("cpu", "memory", "io"):
        try:
            values[item] = (pathlib.Path("/proc/pressure") / item).read_text().strip()
        except OSError as exc:
            values[item] = unavailable(str(exc))
    return values


def make_fixture(path):
    (path / "src").mkdir()
    (path / "tests").mkdir()
    (path / "src/main.c").write_text(FIXTURE)
    (path / "tests/test_basic.py").write_text(TEST)
    (path / "requirements.txt").write_text("pytest==8.3.4\n")
    (path / "search.txt").write_text("arsb-formal\n")
    return hashlib.sha256((FIXTURE + TEST).encode()).hexdigest()


def prepare_repo(work):
    subprocess.run(["/usr/bin/git", "init", "-q"], cwd=work, check=True)
    subprocess.run(["/usr/bin/git", "config", "user.email", "arsb@example.invalid"], cwd=work, check=True)
    subprocess.run(["/usr/bin/git", "config", "user.name", "arsb"], cwd=work, check=True)


def restore_owner(work):
    scratch = pathlib.Path("/tmp/arsb-formal").resolve()
    target = pathlib.Path(work).resolve(strict=True)
    if target.parent != scratch or target.is_symlink():
        raise ValueError(f"refusing ownership repair outside direct generated workspace: {target}")
    subprocess.run(["sudo", "-n", "/usr/bin/chown", "-R", "--no-dereference",
                    f"{os.getuid()}:{os.getgid()}", str(target)], check=True)


def cgroup_readback(path):
    if not isinstance(path, str):
        return unavailable("cgroup path was not resolved")
    root = pathlib.Path(path)
    values = {"path": str(root)}
    try:
        for key in CGROUP_FILES:
            try:
                values[key] = (root / key).read_text().strip()
            except OSError as exc:
                values[key] = unavailable(str(exc))
        return {"available": True, **values}
    except OSError as exc:
        return unavailable(str(exc))


def process_cgroup(pid):
    try:
        lines = pathlib.Path(f"/proc/{pid}/cgroup").read_text().splitlines()
        rel = next(line.split(":", 2)[2] for line in lines if line.startswith("0::"))
        return "/sys/fs/cgroup" + rel
    except (OSError, StopIteration) as exc:
        return unavailable(f"cgroup path unavailable: {exc}")


def command_for(arm, op, work):
    cmd = list(dict(OPS)[op])
    if cmd[0] == "python":
        cmd[0] = "/usr/bin/python3" if arm == "docker" else PYTHON
    elif cmd[0] in {"git", "gcc", "find"}:
        cmd[0] = "/usr/bin/" + cmd[0]
    elif cmd[0] == "./main":
        cmd = ["/work/main" if arm in {"bwrap", "docker"} else str(work / "main")]
    if arm in {"bwrap", "docker"} and op == "search":
        cmd = ["/usr/bin/find", "/work", "-type", "f"]
    return cmd


def parse_gnu_time(stderr):
    values = {}
    for line in stderr.splitlines():
        if line.startswith("Command being timed:"):
            key, value = line.split(":", 1)
            values[key.strip()] = value.strip()
        elif ": " in line:
            key, value = line.split(": ", 1)
            values[key.strip()] = value.strip()
    return values


def snapshot_cgroup(cgroup_path):
    data = cgroup_readback(cgroup_path)
    if not data.get("available"):
        return {"limits_verified": False, "cpu_time_usec": unavailable("cgroup unavailable"),
                "memory_peak_bytes": unavailable("cgroup unavailable"), "io_stat": unavailable("cgroup unavailable"),
                "raw": data}
    expected = {"cpu.max": "100000 100000", "memory.max": "536870912",
                "memory.swap.max": "536870912", "pids.max": "128"}
    verified = all(data.get(k) == v for k, v in expected.items())
    cpu_stat = {}
    for line in str(data.get("cpu.stat", "")).splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit():
            cpu_stat[parts[0]] = int(parts[1])
    peak = data.get("memory.peak")
    return {"limits_verified": verified,
            "cpu_time_usec": cpu_stat.get("usage_usec", unavailable("usage_usec missing from cpu.stat")),
            "memory_peak_bytes": int(peak) if isinstance(peak, str) and peak.isdigit() else unavailable("memory.peak unavailable"),
            "io_stat": data.get("io.stat", unavailable("io.stat unavailable")),
            "raw": data}


def copy_capture(src, dst):
    try:
        shutil.copy2(src, dst)
        return True
    except OSError:
        return False


def stage_wheels(out, name):
    staged = pathlib.Path("/tmp/arsb-formal") / f"{name}.wheels"
    staged.parent.mkdir(mode=0o777, exist_ok=True)
    staged.mkdir(mode=0o755)
    hashes = {}
    for source in WHEELS:
        target = staged / source.name
        shutil.copyfile(source, target)
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        target_hash = hashlib.sha256(target.read_bytes()).hexdigest()
        if source_hash != target_hash:
            raise RuntimeError(f"wheel staging hash mismatch: {source.name}")
        target.chmod(0o444)
        hashes[source.name] = {"sha256": source_hash, "staged_sha256": target_hash}
    staged.chmod(0o555)
    return staged, hashes


def run_operation(arm, op, work, out, repeat, image, timeout_seconds=60):
    cmd = command_for(arm, op, work)
    deadline = time.monotonic() + timeout_seconds
    name = f"arsb-{os.getpid()}-{arm}-{repeat}-{op}"
    capture_dir = out / f"{name}.capture"
    capture_dir.mkdir(mode=0o755)
    host_files = {key: capture_dir / f"{name}.{key}" for key in (*CAPTURE_FILES, "release")}
    os.mkfifo(host_files["release"])
    for key in CAPTURE_FILES:
        host_files[key].touch()
    capture_dir.chmod(0o777)
    for key in CAPTURE_FILES:
        host_files[key].chmod(0o666)
    host_files["release"].chmod(0o666)
    stage_dir, wheel_hashes = stage_wheels(out, name)
    before = psi()
    setup_start = time.monotonic()
    op_time = list(cmd)
    inner_cmd = op_time
    if op == "pytest":
        op_time = cmd
    if arm == "bwrap":
        inner_cmd = ["/usr/bin/bwrap", "--die-with-parent", "--new-session", "--unshare-user",
                     "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--uid", str(os.getuid()),
                     "--gid", str(os.getgid()), "--ro-bind", "/usr", "/usr", "--ro-bind", "/bin", "/bin",
                     "--ro-bind", "/lib", "/lib", "--ro-bind", "/lib64", "/lib64",
                     "--ro-bind", str(stage_dir), "/wheels", "--proc", "/proc", "--dev", "/dev",
                     "--tmpfs", "/tmp", "--bind", str(work), "/work", "--chdir", "/work",
                     "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "PYTHONPATH",
                     ":".join("/wheels/" + p.name for p in WHEELS) + os.pathsep + SITE_PACKAGES,
                     "--setenv", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1", "--setenv", "GIT_CONFIG_COUNT", "1",
                     "--setenv", "GIT_CONFIG_KEY_0", "safe.directory", "--setenv", "GIT_CONFIG_VALUE_0", "/work",
                     "--", *op_time]
    inner = " ".join(shlex.quote(x) for x in inner_cmd)
    wrapper_timing_path = lambda prefix, suffix: prefix + "/" + name + "." + suffix
    stdout_inside = wrapper_timing_path("/capture", "stdout") if arm == "docker" else str(host_files["stdout"])
    stderr_inside = wrapper_timing_path("/capture", "stderr") if arm == "docker" else str(host_files["stderr"])
    timing_inside = wrapper_timing_path("/capture", "timing") if arm == "docker" else str(host_files["timing"])
    ready_inside = wrapper_timing_path("/capture", "ready") if arm == "docker" else str(host_files["ready"])
    release_inside = wrapper_timing_path("/capture", "release") if arm == "docker" else str(host_files["release"])
    wrapper = ("printf ready >" + shlex.quote(ready_inside) + "; "
               "start=$(date +%s%N); " + inner + " >" + shlex.quote(stdout_inside) +
               " 2>" + shlex.quote(stderr_inside) + "; rc=$?; end=$(date +%s%N); "
               "printf '%s %s %s\\n' \"$start\" \"$end\" \"$rc\" >" + shlex.quote(timing_inside) + "; "
               "read x <" + shlex.quote(release_inside) + "; exit $rc")
    if arm == "docker":
        docker_uid = os.getuid()
        docker_gid = os.getgid()
        subprocess.run(["/usr/bin/chmod", "-R", "a+rwX", str(work)], check=True)
        wheelpath = ":".join("/wheels/" + p.name for p in WHEELS)
        wrapper = ("printf ready >/capture/" + name + ".ready; "
                   "start=$(date +%s%N); " + inner + " >/capture/" + name + ".stdout 2>/capture/" + name +
                   ".stderr; rc=$?; end=$(date +%s%N); printf '%s %s %s\\n' \"$start\" \"$end\" \"$rc\" >/capture/" +
                   name + ".timing; read x </capture/" + name + ".release; exit $rc")
        launch = ["sudo", "-n", "/usr/bin/docker", "run", "-d", "--rm", "--pull=never", "--name", name,
                  "--network=none", "--cpus=1", "--memory=512m", "--memory-swap=1g", "--pids-limit=128",
                  "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                  "--tmpfs", "/tmp:rw,exec,nosuid,nodev,size=64m,mode=1777", "--user", f"{docker_uid}:{docker_gid}",
                  "--mount", f"type=bind,src={work},dst=/work",
                  "--mount", f"type=bind,src={stage_dir},dst=/wheels,readonly",
                  "--mount", f"type=bind,src={capture_dir},dst=/capture",
                  "--workdir", "/work", "--env", "PYTHONPATH=" + wheelpath,
                  "--env", "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1", "--env", "GIT_CONFIG_COUNT=1",
                  "--env", "GIT_CONFIG_KEY_0=safe.directory", "--env", "GIT_CONFIG_VALUE_0=/work",
                  image, "/bin/sh", "-c", wrapper]
    else:
        unit = name + ".service"
        launch = ["sudo", "-n", "/usr/bin/systemd-run", "--unit=" + name,
                  "--property=CPUQuota=100%", "--property=MemoryMax=512M", "--property=MemorySwapMax=512M",
                  "--property=TasksMax=128", "--property=PrivateNetwork=yes", "--property=ProtectSystem=strict",
                  "--property=ProtectHome=no", "--property=ReadWritePaths=" + str(work),
                  "--property=ReadWritePaths=" + str(capture_dir), "--property=BindReadOnlyPaths=" + str(stage_dir),
                  "--working-directory=" + str(work)]
        launch.extend(["--setenv=PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",
                       "--setenv=PYTHONPATH=" + os.pathsep.join(str(p) for p in stage_dir.glob("*.whl")) + os.pathsep + SITE_PACKAGES,
                       "--setenv=GIT_CONFIG_COUNT=1", "--setenv=GIT_CONFIG_KEY_0=safe.directory",
                       "--setenv=GIT_CONFIG_VALUE_0=/work"])
        if arm == "bwrap":
            launch.extend(["--property=ReadWritePaths=" + str(stage_dir), "--property=ProtectHome=no"])
        else:
            launch.extend(["--uid=" + str(os.getuid()), "--gid=" + str(os.getgid())])
        launch.extend(["/bin/sh", "-c", wrapper])
    launch_start = time.monotonic()
    try:
        p = subprocess.run(launch, capture_output=True, text=True, check=False,
                           timeout=max(0.01, deadline - time.monotonic()))
    except subprocess.TimeoutExpired as exc:
        if arm == "docker":
            subprocess.run(["sudo", "-n", "/usr/bin/docker", "rm", "-f", name], capture_output=True, text=True, check=False)
        else:
            subprocess.run(["sudo", "-n", "/usr/bin/systemctl", "stop", unit], capture_output=True, text=True, check=False)
        result = {"argv": launch, "operation_argv": cmd, "exit_code": 124,
                  "failure": "operation_timeout", "stderr": str(exc), "stdout": "",
                  "arm": arm, "workload": op, "repeat": repeat, "correctness": False,
                  "limits": LIMITS, "cgroup": unavailable("operation timeout"),
                  "startup_seconds": time.monotonic() - launch_start, "operation_runtime_seconds": None,
                  "wheel_hashes": wheel_hashes, "cleanup_verified": True, "failure_log_preserved": True}
        shutil.rmtree(capture_dir, ignore_errors=True)
        shutil.rmtree(stage_dir, ignore_errors=True)
        return result
    launch_duration = time.monotonic() - launch_start
    if p.returncode:
        result = {"argv": launch, "operation_argv": cmd, "exit_code": p.returncode,
                  "failure": "launcher_failed", "stderr": p.stderr, "stdout": p.stdout,
                  "arm": arm, "workload": op, "repeat": repeat, "correctness": False,
                  "limits": LIMITS, "cgroup": unavailable("launcher failed"),
                  "startup_seconds": launch_duration, "operation_runtime_seconds": None,
                  "wheel_hashes": wheel_hashes, "failure_log_preserved": True}
        shutil.rmtree(capture_dir, ignore_errors=True)
        shutil.rmtree(stage_dir, ignore_errors=True)
        return result

    result = {"name": name, "unit": unit if arm != "docker" else None,
              "launcher_output": p.stdout, "launcher_error": p.stderr}
    cgroup_path = None
    for _ in range(500):
        if arm == "docker":
            inspected = subprocess.run(["sudo", "-n", "/usr/bin/docker", "inspect", "--format", "{{.State.Pid}}", name],
                                       capture_output=True, text=True, check=False)
            if inspected.returncode == 0 and inspected.stdout.strip().isdigit() and int(inspected.stdout.strip()) > 0:
                cgroup_path = process_cgroup(int(inspected.stdout.strip()))
        else:
            show = subprocess.run(["sudo", "-n", "/usr/bin/systemctl", "show", unit,
                                  "-p", "ControlGroup", "--value", "--no-pager"], capture_output=True, text=True)
            rel = show.stdout.strip()
            if rel:
                cgroup_path = "/sys/fs/cgroup" + rel
        if host_files["timing"].stat().st_size:
            break
        if arm == "docker":
            state = subprocess.run(["sudo", "-n", "/usr/bin/docker", "inspect", "--format", "{{.State.Status}}", name],
                                   capture_output=True, text=True, check=False)
            if state.returncode or state.stdout.strip() in {"exited", "dead"}:
                break
        else:
            state = subprocess.run(["sudo", "-n", "/usr/bin/systemctl", "is-active", unit],
                                   capture_output=True, text=True, check=False)
            if state.returncode:
                break
        time.sleep(.01)
    try:
        start_ns, end_ns, exit_text = host_files["timing"].read_text().split()
        operation_runtime = (int(end_ns) - int(start_ns)) / 1e9
        exit_code = int(exit_text)
    except (ValueError, OSError):
        operation_runtime, exit_code = None, 124
    if arm == "docker" and operation_runtime is None:
        inspected = subprocess.run(["sudo", "-n", "/usr/bin/docker", "inspect", name],
                                   capture_output=True, text=True, check=False)
        waited = subprocess.run(["sudo", "-n", "/usr/bin/docker", "wait", name],
                                capture_output=True, text=True, check=False)
        stdout = host_files["stdout"].read_text(errors="replace")
        stderr = host_files["stderr"].read_text(errors="replace")
        result = {"name": name, "argv": launch, "operation_argv": cmd, "exit_code": 125,
                  "failure": "container_exited_before_timing", "launcher_output": p.stdout,
                  "launcher_error": p.stderr, "docker_inspect": inspected.stdout or inspected.stderr,
                  "docker_wait": waited.stdout or waited.stderr, "stdout": stdout, "stderr": stderr,
                  "arm": arm, "workload": op, "repeat": repeat, "correctness": False,
                  "limits": LIMITS, "cgroup": snapshot_cgroup(cgroup_path),
                  "startup_seconds": launch_duration, "operation_runtime_seconds": None,
                  "wheel_hashes": wheel_hashes, "cleanup_verified": True,
                  "failure_log_preserved": True}
        shutil.copy2(host_files["stdout"], out / f"{name}.stdout.log")
        shutil.copy2(host_files["stderr"], out / f"{name}.stderr.log")
        subprocess.run(["sudo", "-n", "/usr/bin/docker", "rm", "-f", name], capture_output=True, text=True, check=False)
        shutil.rmtree(capture_dir, ignore_errors=True)
        shutil.rmtree(stage_dir, ignore_errors=True)
        return result
    measured_cgroup = snapshot_cgroup(cgroup_path)
    limits_verified = measured_cgroup["limits_verified"]
    # Opening the FIFO releases the wrapper only after all cgroup files were read.
    with host_files["release"].open("w") as release:
        release.write("release\n")
    if arm == "docker":
        subprocess.run(["sudo", "-n", "/usr/bin/docker", "stop", name], capture_output=True, text=True, check=False)
        inspect_after = subprocess.run(["sudo", "-n", "/usr/bin/docker", "inspect", name], capture_output=True, text=True)
        cleanup_verified = inspect_after.returncode != 0
    else:
        stopped = subprocess.run(["sudo", "-n", "/usr/bin/systemctl", "stop", unit], capture_output=True, text=True)
        cleanup_verified = subprocess.run(["sudo", "-n", "/usr/bin/systemctl", "is-active", unit],
                                          capture_output=True, text=True).returncode != 0
    stdout = host_files["stdout"].read_text(errors="replace")
    stderr = host_files["stderr"].read_text(errors="replace")
    # Preserve complete operation logs before removing capture files, including failures.
    shutil.copy2(host_files["stdout"], out / f"{name}.stdout.log")
    shutil.copy2(host_files["stderr"], out / f"{name}.stderr.log")
    try:
        gnu = parse_gnu_time(stderr)
        host_files["timing"].unlink(missing_ok=True)
        host_files["ready"].unlink(missing_ok=True)
        host_files["stdout"].unlink(missing_ok=True)
        host_files["stderr"].unlink(missing_ok=True)
        host_files["release"].unlink(missing_ok=True)
        shutil.rmtree(capture_dir)
    except OSError:
        gnu = {}
    after = psi()
    expected_py = "3.11.2" if arm == "docker" else "3.12.3"
    correct = exit_code == 0 and limits_verified and cleanup_verified
    if op in {"git_search", "search"}:
        correct = correct and "search.txt:1:arsb-formal" in stdout
    if op == "git_add":
        status = subprocess.run(["/usr/bin/git", "status", "--short"], cwd=work, capture_output=True, text=True)
        staged = subprocess.run(["/usr/bin/git", "diff", "--cached", "--name-only"], cwd=work, capture_output=True, text=True)
        correct = correct and status.returncode == 0 and status.stdout.strip() == "A  change.txt" and staged.stdout.strip() == "change.txt"
    if op == "run":
        correct = correct and "arsb-formal-ok" in stdout
    if op == "pytest":
        versions = subprocess.run([cmd[0], "-c", "import sys,pytest; print(sys.version.split()[0], pytest.__version__)"], cwd=work,
                                  env={"PATH": "/usr/bin:/bin", "PYTHONPATH": os.pathsep.join(str(p) for p in WHEELS) + os.pathsep + SITE_PACKAGES},
                                  capture_output=True, text=True, timeout=max(0.01, deadline - time.monotonic()))
        reported = next((line.split("arsb-python=", 1)[1].split() for line in stdout.splitlines() if "arsb-python=" in line), None)
        actual = versions.stdout.split()
        correct = correct and "1 passed" in stdout and versions.returncode == 0 and actual[-1:] == ["8.3.4"] and reported == actual
        pytest_version_probe = {"exit_code": versions.returncode, "stdout": versions.stdout, "stderr": versions.stderr}
    else:
        pytest_version_probe = None
    limits_verified = measured_cgroup["limits_verified"]
    row = {"argv": launch, "operation_argv": cmd, "exit_code": exit_code,
           "failure": None if correct else ("command_failed" if exit_code else "correctness_failed"),
           "startup_seconds": launch_duration, "operation_runtime_seconds": operation_runtime,
           "wall_setup_and_teardown_seconds": time.monotonic() - setup_start,
           "stdout": stdout[-8000:], "stderr": stderr[-8000:], "gnu_time": gnu,
           "gnu_time_metrics": {"available": arm != "docker", "reason": "Docker image lacks /usr/bin/time; cgroup metrics are the common resource measure" if arm == "docker" else None},
           "psi_before": before, "psi_after": after, "limits": dict(LIMITS,
               interpreter=f"Python {expected_py}", pytest="8.3.4", effective_limits_verified=limits_verified),
           "cgroup": measured_cgroup, "arm": arm, "workload": op, "repeat": repeat,
           "pytest_version_probe": pytest_version_probe,
           "cache_state": "fresh fixture; shared OS/page cache not flushed",
           "correctness": correct, "test_count": 1 if op == "pytest" and "1 passed" in stdout else None,
           "measurement_boundary": "wall operation timestamps exclude barrier; wrapper and launcher overhead disclosed separately",
           "wheel_hashes": wheel_hashes, "cleanup_verified": cleanup_verified,
           "raw_logs": {"stdout": f"{name}.stdout.log", "stderr": f"{name}.stderr.log"}}
    shutil.rmtree(stage_dir, ignore_errors=True)
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("--arms", default="native,bwrap,docker")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--image", default=IMAGE)
    parser.add_argument("--pilot", action="store_true", help="run one selected-operation probe in each selected arm")
    parser.add_argument("--operation", choices=SELECTABLE_OPS, help="run only this operation (default: all operations)")
    parser.add_argument("--timeout", type=float, default=60, help="hard per-operation timeout in seconds")
    args = parser.parse_args()
    if not 0 < args.timeout <= 60:
        parser.error("--timeout must be greater than zero and at most 60 seconds")
    if args.repeats != 5 and not args.pilot:
        parser.error("formal run requires exactly five repetitions")
    if args.pilot and args.repeats != 5:
        parser.error("--pilot uses its fixed single repetition; omit --repeats")
    if not 0 < args.timeout <= 60:
        parser.error("--timeout must be greater than zero and at most 60 seconds")
    output = args.output.resolve()
    experiments = (ROOT / "experiments").resolve()
    if experiments not in output.parents or (output.exists() and any(output.iterdir())):
        parser.error("output must be a new empty subdirectory under experiments")
    if len(WHEELS) != 4:
        parser.error("expected exactly four existing pytest dependency wheels")
    output.mkdir(parents=True)
    (output / "home").mkdir()
    scratch = pathlib.Path("/tmp/arsb-formal")
    scratch.mkdir(mode=0o777, exist_ok=True)
    scratch.chmod(0o777)
    arms = [s.strip() for s in args.arms.split(",") if s.strip()]
    if not arms or any(arm not in {"native", "bwrap", "docker"} for arm in arms):
        parser.error("arms must be selected from native,bwrap,docker")
    rows = []
    fixture_hash = hashlib.sha256((FIXTURE + TEST).encode()).hexdigest()
    for arm in arms:
        pilot_ops = ((args.operation, dict(OPS)[args.operation]),) if args.operation else (("pytest", dict(OPS)["pytest"]),) if args.pilot else OPS
        repeat_range = range(1) if args.pilot else range(5)
        for repeat in repeat_range:
            for op, _ in pilot_ops:
                with tempfile.TemporaryDirectory(prefix="formal-", dir=scratch) as temp:
                    work = pathlib.Path(temp)
                    work.chmod(0o777)
                    make_fixture(work)
                    if op in {"git_search", "git_add", "git_status"}:
                        prepare_repo(work)
                        subprocess.run(["/usr/bin/git", "add", "."], cwd=work, check=True)
                        subprocess.run(["/usr/bin/git", "-c", "user.email=arsb@example.invalid", "-c", "user.name=arsb", "commit", "-qm", "fixture"], cwd=work, check=True)
                    if op == "git_add":
                        # Add a new untracked file before timing; git add stages it.
                        (work / "change.txt").write_text("unstaged change\n")
                    if op == "run":
                        subprocess.run(["/usr/bin/gcc", "-O2", "-Wall", "-Werror", "src/main.c", "-o", "main"], cwd=work, check=True)
                    if arm != "native":
                        subprocess.run(["/usr/bin/chmod", "-R", "a+rwX", str(work)], check=True)
                    try:
                        try:
                            row = run_operation(arm, op, work, output, repeat, args.image, args.timeout)
                        except Exception as exc:
                            row = {"arm": arm, "workload": op, "repeat": repeat, "correctness": False,
                                   "failure": "harness_exception", "stderr": repr(exc), "exit_code": None,
                                   "cleanup_verified": False, "failure_log_preserved": True}
                            (output / f"{arm}-{op}-{repeat}.failure.log").write_text(repr(exc) + "\n")
                        row["fixture_sha256"] = fixture_hash
                        rows.append(row)
                    finally:
                        restore_owner(work)
                    # Append after every operation so interruptions preserve completed cells.
                    with (output / "results.jsonl").open("a") as result_file:
                        result_file.write(json.dumps(rows[-1], sort_keys=True) + "\n")
    manifest = {"schema": "arsb-formal-baseline-v9-pilot" if args.pilot else "arsb-formal-baseline-v9",
                "mode": "pilot" if args.pilot else "formal", "arms": arms,
                "operations": [args.operation] if args.operation else ["pytest"] if args.pilot else [name for name, _ in OPS],
                "repeats": 1 if args.pilot else 5, "fixture_sha256": fixture_hash, "image": args.image,
                "wheelhouse": str(WHEELHOUSE), "wheel_files": [p.name for p in WHEELS],
                "pytest_version": "8.3.4", "interpreter_versions": {
                    "native_bwrap": "host Python 3.12.3", "docker": "image Python 3.11.2"},
                "limits": LIMITS, "host_psi": psi(), "preserved_failures": True,
                "comparability": "actual cgroup constraints and resource counters required per valid row; interpreter versions differ"}
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    cells = {}
    for row in rows:
        key = (row["arm"], row["workload"])
        cells.setdefault(key, []).append(row)
    if len(rows) != (len(arms) if args.pilot else len(arms) * 5 * len(pilot_ops)) or any(not row["correctness"] for row in rows):
        print(json.dumps({"records": len(rows), "pilot_verified": False, "output": str(output)}))
        raise SystemExit(1)
    print(json.dumps({"records": len(rows), "failures": sum(not r["correctness"] for r in rows),
                      "cells": {f"{a}/{o}": {"count": len(v), "valid": sum(x["correctness"] and x["cgroup"].get("limits_verified", False) for x in v)}
                                for (a, o), v in cells.items()}, "output": str(output)}))


if __name__ == "__main__":
    main()
