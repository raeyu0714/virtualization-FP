#!/usr/bin/env python3
"""Small, dependency-free agent task resource scheduler and monitor."""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass
class Task:
    task_id: str
    command: list[str]
    status: str = "queued"
    queued_at: float = 0.0
    started_at: float | None = None
    finished_at: float | None = None
    exit_code: int | None = None
    peak_rss_kb: int | None = None
    cpu_seconds: float | None = None
    stdout: str = ""
    stderr: str = ""


class ResourceMonitor:
    """Read Linux procfs and cgroup v2 counters without host-wide changes."""
    @staticmethod
    def snapshot() -> dict[str, Any]:
        out: dict[str, Any] = {"timestamp": time.time()}
        try:
            fields = {}
            for line in Path("/proc/stat").read_text().splitlines():
                if line.startswith("cpu "):
                    vals = list(map(int, line.split()[1:]))
                    fields = {"cpu_ticks_total": sum(vals), "cpu_ticks_idle": vals[3] + vals[4]}
                    break
            out.update(fields)
        except (OSError, ValueError):
            pass
        try:
            for line in Path("/proc/meminfo").read_text().splitlines():
                k, v = line.split(":", 1)
                if k in {"MemTotal", "MemAvailable", "Cached", "SwapFree"}:
                    out[k.lower() + "_kb"] = int(v.strip().split()[0])
        except (OSError, ValueError):
            pass
        try:
            for line in Path("/proc/pressure/memory").read_text().splitlines():
                out["memory_psi_" + line.split()[0]] = dict(
                    (p.split("=", 1)[0], float(p.split("=", 1)[1]))
                    for p in line.split()[1:] if "=" in p
                )
        except (OSError, ValueError):
            pass
        try:
            for line in Path("/proc/pressure/cpu").read_text().splitlines():
                out["cpu_psi_" + line.split()[0]] = dict(
                    (p.split("=", 1)[0], float(p.split("=", 1)[1]))
                    for p in line.split()[1:] if "=" in p
                )
        except (OSError, ValueError):
            pass
        try:
            for line in Path("/proc/pressure/io").read_text().splitlines():
                out["io_psi_" + line.split()[0]] = dict(
                    (p.split("=", 1)[0], float(p.split("=", 1)[1]))
                    for p in line.split()[1:] if "=" in p
                )
        except (OSError, ValueError):
            pass
        try:
            out["network_rx_bytes"] = out["network_tx_bytes"] = 0
            for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
                iface, values = line.split(":", 1)
                if iface.strip() != "lo":
                    v = list(map(int, values.split()))
                    out["network_rx_bytes"] += v[0]
                    out["network_tx_bytes"] += v[8]
        except (OSError, ValueError):
            pass
        return out


class Scheduler:
    def __init__(self, concurrency: int, memory_budget_kb: int, out: Path):
        if concurrency < 1 or memory_budget_kb < 1:
            raise ValueError("concurrency and memory budget must be positive")
        self.concurrency, self.memory_budget_kb, self.out = concurrency, memory_budget_kb, out
        self.out.mkdir(parents=True, exist_ok=True)
        self.tasks: list[Task] = []
        self.trace = self.out / "events.jsonl"
        self.metrics = self.out / "metrics.csv"

    def log(self, event: dict[str, Any]) -> None:
        with self.trace.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, sort_keys=True) + "\n")

    def run(self, command: list[str], timeout: float = 300) -> Task:
        t = Task(uuid.uuid4().hex, command, queued_at=time.time())
        self.tasks.append(t)
        self.log({"event": "queued", "task_id": t.task_id, "time": t.queued_at})
        try:
            decision_started = time.monotonic()
            self._admit()
            decision_seconds = time.monotonic() - decision_started
        except (MemoryError, RuntimeError) as exc:
            t.status, t.exit_code, t.stderr = "rejected", 125, str(exc)
            t.finished_at = time.time()
            self.log({"event": "rejected", "task_id": t.task_id, "time": t.finished_at,
                      "reason": str(exc)})
            self._write_csv()
            return t
        t.started_at = time.time()
        t.status = "running"
        self.log({"event": "started", "task_id": t.task_id, "time": t.started_at,
                  "scheduler_decision_seconds": decision_seconds})
        before = ResourceMonitor.snapshot()
        try:
            with tempfile.TemporaryFile() as stdout_file, tempfile.TemporaryFile() as stderr_file:
                process = subprocess.Popen(command, stdout=stdout_file, stderr=stderr_file,
                                           start_new_session=True, close_fds=True)
                try:
                    deadline = time.monotonic() + timeout
                    while True:
                        waited_pid, status, usage = os.wait4(process.pid, os.WNOHANG)
                        if waited_pid == process.pid:
                            process.returncode = os.waitstatus_to_exitcode(status)
                            break
                        if time.monotonic() >= deadline:
                            os.killpg(process.pid, signal.SIGTERM)
                            try:
                                process.wait(timeout=2)
                            except subprocess.TimeoutExpired:
                                os.killpg(process.pid, signal.SIGKILL)
                                process.wait()
                            t.status, t.exit_code, usage = "timeout", 124, None
                            break
                        time.sleep(0.01)
                    if t.status == "running":
                        t.exit_code = process.returncode
                        t.status = "succeeded" if process.returncode == 0 else "failed"
                    stdout_file.seek(0); t.stdout = stdout_file.read().decode(errors="replace")
                    stderr_file.seek(0); t.stderr = stderr_file.read().decode(errors="replace")
                except BaseException:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait()
                    raise
        except OSError as exc:
            t.status, t.exit_code, t.stderr = "failed", 127, str(exc)
            usage = None
        t.finished_at = time.time()
        if usage is not None:
            t.peak_rss_kb = int(usage.ru_maxrss)
            t.cpu_seconds = float(usage.ru_utime + usage.ru_stime)
        after = ResourceMonitor.snapshot()
        self.log({"event": "finished", "task_id": t.task_id, "time": t.finished_at,
                  "status": t.status, "exit_code": t.exit_code,
                  "cpu_seconds": t.cpu_seconds, "peak_rss_kb": t.peak_rss_kb,
                  "monitor_before": before, "monitor_after": after})
        self._write_csv()
        return t

    def _admit(self) -> None:
        # Admission uses available host memory; it never reclaims memory from running tasks.
        available = ResourceMonitor.snapshot().get("memavailable_kb")
        if available is None:
            raise RuntimeError("admission denied: MemAvailable is unavailable")
        if available < self.memory_budget_kb:
            raise MemoryError(f"admission denied: available={available} KB, budget={self.memory_budget_kb} KB")

    def _write_csv(self) -> None:
        keys = list(asdict(self.tasks[0]).keys()) if self.tasks else []
        with self.metrics.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            for task in self.tasks:
                row = asdict(task)
                row["command"] = json.dumps(row["command"])
                w.writerow(row)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--memory-budget-mb", type=int, default=512)
    parser.add_argument("--output", type=Path, default=Path("results"))
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.command and args.command[0] == "--":
        args.command = args.command[1:]
    if not args.command:
        parser.error("provide a command after --")
    task = Scheduler(args.concurrency, args.memory_budget_mb * 1024, args.output).run(args.command, args.timeout)
    print(json.dumps(asdict(task), ensure_ascii=False))
    return task.exit_code or 0

if __name__ == "__main__":
    raise SystemExit(main())
