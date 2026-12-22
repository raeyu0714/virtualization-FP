"""WSL2 demo. Keep all measured results separate from the archived experiments."""
import argparse
import concurrent.futures as futures
import contextlib
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from runtime.scripts.adaptive_admission import decide_pressure
from runtime.scripts.cgroup_metrics import snapshot

ROOT = Path(__file__).resolve().parent
HOME = Path.home() / ".cache/vfp"
DATA = (HOME / "current").resolve()
OUT = ROOT / "demo-runs"
BUILD = ROOT / "runtime/build-demo.sh"
MIB = 1024**2
MATRIX = [
    ("full-cap", "AAAA", "warm"), ("fixed", "AAAA", "warm"),
    ("adaptive", "AAAA", "warm"), ("cache-aware", "AAAA", "warm"),
    ("adaptive", "AAAA", "cold"), ("cache-aware", "AAAA", "cold"),
    ("full-cap", "AAAA", "cold"), ("cache-aware", "ABAB", "warm"),
]


def call(*cmd, **kwargs):
    return subprocess.check_output(cmd, text=True, timeout=30, **kwargs).strip()


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2) + "\n")
    tmp.replace(path)


def digest(path):
    h = hashlib.sha256()
    for file in sorted(path.rglob("*")):
        if file.is_symlink():
            raise ValueError(f"unexpected link {file}")
        if file.is_file():
            h.update(str(file.relative_to(path)).encode() + b"\0")
            h.update(hashlib.sha256(file.read_bytes()).digest())
    return h.hexdigest()


def identity():
    if not (DATA / "seed").is_dir() or not any((DATA / "seed").iterdir()):
        raise RuntimeError("Run bash runtime/prepare-demo.sh first")
    if any((DATA / "cold").iterdir()):
        raise RuntimeError("cold cache is not empty")
    return dict(image=call("docker", "inspect", "--type=image", "-f", "{{.Id}}", "vfp:demo"),
                build=hashlib.sha256(BUILD.read_bytes()).hexdigest(),
                **{x: digest(DATA / x) for x in ("A", "B", "seed")})


def verify(cg, cap):
    for key, expected in {"memory.max": str(cap*MIB), "memory.swap.max": "0",
                          "cpu.max": "400000 100000"}.items():
        if (cg / key).read_text().strip() != expected:
            raise RuntimeError(f"{cg}/{key} expected {expected}")


@contextlib.contextmanager
def parent():
    unit = "vfp" + uuid.uuid4().hex[:12] + ".slice"
    cg = Path("/sys/fs/cgroup") / unit
    admin = ["wsl.exe", "-d", os.environ["WSL_DISTRO_NAME"], "-u", "root", "--exec"]
    call(*admin, "busctl", "call", "org.freedesktop.systemd1", "/org/freedesktop/systemd1",
         "org.freedesktop.systemd1.Manager", "StartTransientUnit", "ssa(sv)a(sa(sv))",
         unit, "fail", "3", "MemoryMax", "t", str(2432*MIB), "MemorySwapMax", "t", "0",
         "CPUQuotaPerSecUSec", "t", "4000000", "0")
    try:
        for _ in range(100):
            if (cg/"cpu.max").exists():
                break
            time.sleep(.02)
        verify(cg, 2432)
        yield cg
    finally:
        call(*admin, "systemctl", "stop", unit)
        if cg.exists():
            raise RuntimeError(f"slice remains: {unit}")


def worker(cg, image, folder, name, mounts, command, deadline):
    container = cg.stem + name
    with tempfile.TemporaryDirectory(dir=HOME) as work:
        args = ["docker", "run", "-d", "--name", container, "--network=none",
                "--user", f"{os.getuid()}:{os.getgid()}", "--cap-drop=ALL",
                "--security-opt=no-new-privileges", "--read-only", "--pids-limit=512",
                "--memory=2048m", "--memory-swap=2048m", "--cpus=4",
                "--cgroup-parent", cg.name, "-v", work + ":/tmp"]
        for src, dst in mounts:
            args.extend(["-v", f"{src}:{dst}:ro"])
        try:
            cid = call(*args, image, "sleep", "infinity")
            child = cg / f"docker-{cid}.scope"
            verify(cg, 2432)
            verify(child, 2048)
            if (child/"pids.max").read_text().strip() != "512":
                raise RuntimeError("pids limit mismatch")
            start = time.monotonic()
            with (folder/f"{name}.log").open("w") as log:
                try:
                    rc = subprocess.run(["docker", "exec", container, *command],
                                        stdout=log, stderr=subprocess.STDOUT,
                                        timeout=max(.01, deadline-start)).returncode
                except subprocess.TimeoutExpired:
                    rc = None
            metrics = snapshot(child) if child.exists() else {}
            save(folder/f"{name}.json", metrics)
            kills = metrics.get("memory_events", {}).get("oom_kill", 0)
            status = "timeout" if rc is None else "oom" if kills else "error" if rc else "ok"
            stats = Path(work)/"cache.log"
            lines = stats.read_text().splitlines() if stats.exists() else []
            hits = sum(x in ("direct_cache_hit", "preprocessed_cache_hit") for x in lines)
            if stats.exists():
                shutil.copyfile(stats, folder/f"{name}.cache")
            return dict(task=name, status=status, rc=rc, hits=hits, misses=lines.count("cache_miss"),
                        peak=metrics.get("memory_peak_bytes", 0)/MIB, kills=kills,
                        seconds=round(time.monotonic()-start, 3))
        finally:
            call("docker", "rm", "-f", container)


def reserve(policy, task, cache, profile):
    if policy == "fixed":
        return 1152
    if policy == "full-cap":
        return 2048
    key = task + ("warm" if policy == "adaptive" else cache)
    value = profile.get(key, 2048)
    if type(value) is not int or not 0 < value <= 2048:
        raise ValueError(f"invalid reservation for {key}")
    return value


def show(frame):
    if sys.stdout.isatty():
        print("\033[H\033[2J", end="")
    print(f"{frame['title']}   {frame['t']:6.1f}s   CPU {frame['cpu']:.2f}/4")
    print(f"RAM {frame['ram']:.0f}/2432 MiB   reserved {frame['reserved']}/2304 MiB"
          f"   PSI some {frame['psi']}%   OOM kills {frame['kills']}")
    print("Active", sum(t.endswith(" running") for t in frame["tasks"]), "|",
          "  ".join(frame["tasks"]), flush=True)
    print("\n".join(frame["events"]), flush=True)


def batch(folder, policy, workload, cache, profile, ident, limit):
    folder.mkdir(parents=True)
    if identity() != ident:
        raise RuntimeError("inputs changed, recalibrate")
    title = f"{policy} | {workload} | {cache}"
    print(folder, title, flush=True)
    pending = [f"{v}{i}" for i, v in enumerate(workload, 1)]
    need = {n: reserve(policy, n[0], cache, profile) for n in pending}
    state = dict.fromkeys(pending, "queued")
    active, events, rows = {}, [], []
    maximum = 0
    paused = psi = oom = None
    last_wait = None
    with parent() as cg, futures.ThreadPoolExecutor(4) as pool, \
            (folder/"frames.jsonl").open("w") as stream:
        start = prev = time.monotonic()
        usage = snapshot(cg)["cpu_stat"]["usage_usec"]
        def event(msg):
            events.append(f"{time.monotonic()-start:6.2f}  {msg}")
        while True:
            for f in list(active):
                if f.done():
                    n = active.pop(f)
                    row = f.result()
                    rows.append(row)
                    state[n] = row["status"]
                    event(f"release {n} {state[n]} peak {row['peak']:.0f} MiB")
            verify(cg, 2432)
            s = snapshot(cg)
            now = time.monotonic()
            paused, psi, oom, why = decide_pressure(s, paused, psi, oom, 2432)
            reserved = sum(need[n] for n in active.values())
            if now >= start+limit:
                for n in pending:
                    state[n] = "timeout"
                    rows.append(dict(task=n, status="timeout"))
                pending.clear()
            if pending:
                n = pending[0]
                reason = None
                if policy in ("adaptive", "cache-aware") and paused:
                    reason = why
                elif reserved+need[n] > 2304 or len(active) >= 4:
                    reason = "fixed-2" if policy == "fixed" else "budget"
                if reason:
                    if last_wait != (n, reason):
                        event(f"wait {n} {reason}")
                    last_wait = n, reason
                else:
                    pending.pop(0)
                    mounts = [(DATA/n[0], "/src"), (BUILD, "/build.sh"),
                              (DATA/("seed" if cache == "warm" else "cold"), "/seed")]
                    active[pool.submit(worker, cg, ident["image"], folder, n, mounts,
                                       ["env", "CCACHE_READONLY=1", "bash", "/build.sh"],
                                       start+limit)] = n
                    state[n] = "running"
                    reserved += need[n]
                    maximum = max(maximum, len(active))
                    event(f"admit {n} {reserved}/2304 MiB")
                    last_wait = None
            current = s["cpu_stat"]["usage_usec"]
            frame = dict(title=title, t=round(now-start, 3), ram=s["memory_current_bytes"]/MIB,
                         reserved=reserved, psi=s["memory_pressure"]["some"]["avg10"],
                         cpu=(current-usage)/1e6/max(now-prev, .001), kills=oom[1],
                         tasks=[f"{k} {need[k]} {v}" for k,v in state.items()], events=events[-5:])
            usage, prev = current, now
            print(json.dumps(frame), file=stream, flush=True)
            if sys.stdout.isatty():
                show(frame)
            if not pending and not active:
                break
            if not pending or last_wait:
                if active:
                    futures.wait(active, timeout=.25, return_when=futures.FIRST_COMPLETED)
                else:
                    time.sleep(.25)
        save(folder/"parent.json", s)
    if identity() != ident:
        raise RuntimeError("input integrity failed")
    result = dict(policy=policy, workload=workload, cache=cache, seconds=frame["t"],
                  peak=round(s["memory_peak_bytes"]/MIB, 1), kills=oom[1], concurrency=maximum,
                  passed=sum(r["status"]=="ok" for r in rows),
                  timeout=sum(r["status"]=="timeout" for r in rows))
    save(folder/"result.json", dict(summary=result, workers=rows, events=events,
                                    identity=ident, reservations=need, deadline=limit))
    print(result, rows, flush=True)
    return result, rows


def calibrate(folder):
    ident = identity()
    profile = {}
    elapsed = []
    for task, cache in (("A","warm"), ("B","warm"), ("A","cold")):
        result, (row,) = batch(folder/(task+cache), "full-cap", task, cache, {}, ident, 600)
        if (row["status"] != "ok" or row["peak"] <= 0 or not row["misses"]
                or (cache == "cold" and row["hits"]) or (task+cache == "Awarm" and not row["hits"])):
            raise RuntimeError(f"invalid calibration: {row}")
        profile[task+cache] = min(2048, math.ceil(row["peak"]*1.3/64)*64)
        elapsed.append(result["seconds"])
    config = dict(protocol=2, identity=ident, profile=profile, deadline=max(600, math.ceil(6*max(elapsed))),
                  calibration=folder.name)
    save(folder/"profile.json", config)
    save(OUT/"profile.json", config)
    print(config, flush=True)


def matrix(folder, config, repeats):
    with (folder/"summary.csv").open("x", newline="") as table:
        for rep in range(1, repeats+1):
            for i, (policy, workload, cache) in enumerate(MATRIX, 1):
                result, rows = batch(folder/f"R{rep}E{i}", policy, workload, cache,
                                     config["profile"], config["identity"], config["deadline"])
                entry = dict(repeat=rep, experiment=f"E{i}", **result)
                if table.tell() == 0:
                    writer = csv.DictWriter(table, entry.keys())
                    writer.writeheader()
                writer.writerow(entry)
                table.flush()
                if any(r["status"] == "error" for r in rows) and not result["kills"]:
                    raise RuntimeError("Unexpected worker failure, inspect logs")


def handoff(folder):
    """Replay archived outputs, exposing only allowed files to each role."""
    archive = ROOT/"experiments/p5-e2e-acceptance-20261130/raw/demo/private"
    image = call("docker", "inspect", "--type=image", "-f", "{{.Id}}", "vfp:demo")
    plan = ("planner", "PLAN.md")
    code = [("core_implementer", f"src/addpkg/{file}.py") for file in ("core","__init__")]
    tests = ("test_writer", "tests/test_add.py")
    roles = {"planner": [plan], "core_implementer": [plan, *code],
             "test_writer": [plan, tests], "integrator": [plan, *code, tests]}
    print("P5 artifact replay | no live model | private workspaces | shared parent")
    folder.mkdir(parents=True)
    records = []
    with parent() as cg, tempfile.TemporaryDirectory(dir=HOME) as temp, \
            futures.ThreadPoolExecutor(1) as pool, (folder/"frames.jsonl").open("w") as stream:
        start = prev = time.monotonic()
        usage = snapshot(cg)["cpu_stat"]["usage_usec"]
        state = dict.fromkeys(roles, "queued")
        events = []
        for role, files in roles.items():
            inbox = Path(temp)/role
            hashes = {}
            for owner, rel in files:
                src = archive/owner/rel
                dst = inbox/rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.resolve() != src or not src.is_file():
                    raise ValueError(src)
                shutil.copyfile(src, dst)
                hashes[rel] = hashlib.sha256(dst.read_bytes()).hexdigest()
                if hashes[rel] != hashlib.sha256(src.read_bytes()).hexdigest():
                    raise ValueError(rel)
            script = """
                cd /in
                test -s PLAN.md
                test ! -e /planner && test ! -e /integrator || exit 1
                if touch /in/write-probe 2>/dev/null; then exit 1; fi
                echo 'Read-only probe passed'
                sha256sum -c /manifest
            """
            script += {
                "planner": "head -n 5 PLAN.md",
                "core_implementer": "test ! -e tests; PYTHONPATH=src python3 -B -c 'from addpkg import add; assert add(1,2)==3'",
                "test_writer": "test ! -e src; python3 -c 'import ast; ast.parse(open(\"tests/test_add.py\").read())'",
                "integrator": "PYTHONPATH=src python3 -B -m pytest -p no:cacheprovider -q tests",
            }[role]
            manifest = Path(temp)/"manifest"
            manifest.write_text("".join(f"{h}  {p}\n" for p,h in hashes.items()))
            future = pool.submit(worker, cg, image, folder, role,
                                 [(inbox,"/in"),(manifest,"/manifest")],
                                 ["sh","-ec",script], time.monotonic()+60)
            state[role] = "running"
            events.append(f"{role} read-only inbox: {', '.join(hashes)}")
            while True:
                done, _ = futures.wait([future], timeout=.1)
                verify(cg, 2432)
                s = snapshot(cg)
                now = time.monotonic()
                current = s["cpu_stat"]["usage_usec"]
                if done:
                    row = future.result()
                    state[role] = row["status"]
                    events.append(f"{role} {row['status']} peak {row['peak']:.1f} MiB")
                frame = dict(title="P5 artifact replay | no live model | serial",
                             t=round(now-start, 3), ram=s["memory_current_bytes"]/MIB,
                             reserved=0 if done else 2048, psi=s["memory_pressure"]["some"]["avg10"],
                             cpu=(current-usage)/1e6/max(now-prev, .001),
                             kills=s["memory_events"]["oom_kill"],
                             tasks=[f"{k} {v}" for k,v in state.items()], events=events[-5:])
                print(json.dumps(frame), file=stream, flush=True)
                if sys.stdout.isatty():
                    show(frame)
                usage, prev = current, now
                if done:
                    break
            print(role, row["status"], list(hashes), (folder/f"{role}.log").read_text())
            records.append(dict(**row, hashes=hashes))
            if row["status"] != "ok":
                raise RuntimeError(role)
        save(folder/"handoff.json", dict(replay=True, image=image, roles=records, parent=snapshot(cg)))


def replay(path, speed):
    previous = 0
    for line in (path/"frames.jsonl").read_text().splitlines():
        frame = json.loads(line)
        time.sleep(max(0, frame["t"]-previous)/speed)
        previous = frame["t"]
        frame["title"] = f"REPLAY {speed:g}x | " + frame["title"]
        show(frame)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("doctor", "calibrate", "handoff"):
        sub.add_parser(action)
    run = sub.add_parser("run")
    run.add_argument("--policy", choices=("full-cap","fixed","adaptive","cache-aware"), required=True)
    run.add_argument("--workload", choices=("AAAA","ABAB","BBBB","A","B"), required=True)
    run.add_argument("--cache", choices=("warm","cold"), required=True)
    sub.add_parser("matrix").add_argument("--repeats", type=int, default=3)
    play = sub.add_parser("replay")
    play.add_argument("folder", type=Path)
    play.add_argument("--speed", type=float, default=8)
    args = parser.parse_args()
    if args.action == "replay":
        if not math.isfinite(args.speed) or args.speed <= 0:
            parser.error("speed must be positive")
        return replay(args.folder, args.speed)
    if args.action == "doctor":
        print(call("uname","-r"), call("docker","info","--format","{{.CgroupDriver}} v{{.CgroupVersion}}"))
        with parent() as cg:
            print("slice verified", cg, snapshot(cg)["memory_pressure"])
        print(identity())
        return
    folder = OUT/(args.action+"-"+time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:5])
    print(folder, flush=True)
    if args.action == "handoff":
        return handoff(folder)
    if args.action == "calibrate":
        return calibrate(folder)
    config = json.loads((OUT/"profile.json").read_text())
    if config.get("protocol") != 2:
        parser.error("run calibrate with transient systemd limits first")
    if args.action == "matrix":
        if args.repeats < 1:
            parser.error("repeats must be positive")
        folder.mkdir()
        save(folder/"profile.json", config)
        return matrix(folder, config, args.repeats)
    result, _ = batch(folder, args.policy, args.workload, args.cache,
                      config["profile"], config["identity"], config["deadline"])
    return int(result["passed"] != len(args.workload))


if __name__ == "__main__":
    sys.exit(main())
