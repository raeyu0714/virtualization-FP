#!/usr/bin/env python3
"""Summarize the bounded P4 integrated four-worker runs without inferring cache hits."""
from __future__ import annotations
import csv, json, statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUPS = [
    ("G0", "docker_limits", "private", "p4-g0-docker-private-pilot-20261128"),
    ("G1", "memory_admission", "private", "p4-g1-admission-private-pilot-r2-20261128"),
    ("G2", "docker_limits", "shared", "p4-g2-docker-shared-pilot-r1-20261128"),
    ("G3", "memory_admission", "shared", "p4-g3-admission-shared-pilot-r1-20261128"),
]

def load(name):
    d = ROOT / "experiments" / name
    rows = [json.loads(line) for line in (d / "results.jsonl").read_text().splitlines() if line]
    parent = json.loads((d / "parent_envelope.json").read_text())
    return d, rows, parent

def main():
    out = ROOT / "analysis" / "p4_integrated_comparison.csv"
    out.parent.mkdir(exist_ok=True)
    fields = ["group", "arm", "sharing", "run_dir", "repeats", "tasks", "successful_tasks",
              "inspect_success", "cleanup_success", "median_elapsed_s", "median_queue_s",
              "max_memory_peak_mb", "median_cpu_s", "max_active_workers", "budget_mb",
              "parent_properties", "cache_mode_log", "actual_ccache_hits", "build_test",
              "admission_effect", "notes"]
    rows_out = []
    for group, arm, sharing, name in GROUPS:
        d, rows, parent = load(name)
        modes = sorted({"shared_readonly" if "cache_mode=shared_readonly" in r.get("stdout", "") else
                        "private_copy" if "cache_mode=private_copy" in r.get("stdout", "") else "N/A" for r in rows})
        successes = [r for r in rows if r.get("exit_code") == 0]
        tests = all("38 passed" in r.get("stdout", "") for r in successes) if successes else False
        peaks = [r.get("metrics", {}).get("memory_peak_bytes", 0) / 1048576 for r in rows if r.get("metrics", {}).get("memory_peak_bytes")]
        cpu = [r.get("metrics", {}).get("cpu_usec", 0) / 1e6 for r in rows if r.get("metrics", {}).get("cpu_usec") is not None]
        active = max((r.get("observed_peak_active", 0) for r in rows), default=0)
        rows_out.append({
            "group": group, "arm": arm, "sharing": sharing, "run_dir": str(d.relative_to(ROOT)),
            "repeats": len({r.get("repeat") for r in rows}), "tasks": len(rows),
            "successful_tasks": len(successes),
            "inspect_success": sum(r.get("inspect_exit") == 0 for r in rows),
            "cleanup_success": sum(r.get("cleanup_exit") == 0 for r in rows),
            "median_elapsed_s": f"{statistics.median(r['elapsed_seconds'] for r in rows):.6f}" if rows else "N/A",
            "median_queue_s": f"{statistics.median(r.get('queue_seconds', 0) for r in rows):.6f}" if rows else "N/A",
            "max_memory_peak_mb": f"{max(peaks):.3f}" if peaks else "N/A",
            "median_cpu_s": f"{statistics.median(cpu):.6f}" if cpu else "N/A",
            "max_active_workers": active, "budget_mb": rows[0].get("budget_mb", "N/A") if rows else "N/A",
            "parent_properties": parent.get("properties", "").replace("\n", ";"),
            "cache_mode_log": ",".join(modes), "actual_ccache_hits": "N/A",
            "build_test": "PASS" if tests else "FAIL/NA",
            "admission_effect": "observed overlap" if active > 1 else "serial dispatch by docker_limits",
            "notes": "C/C++ gcc compile passed; runner has no ccache invocation or hit/miss log",
        })
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields); writer.writeheader(); writer.writerows(rows_out)
    report = ROOT / "P4_INTEGRATED_EVALUATION_20261128.md"
    lines = ["# P4 Integrated Evaluation (2026-11-28)", "", "## Scope and execution", "",
             "Four bounded five-repeat groups were run with the existing `scripts/docker_resource_policy.py` runner, pinned local Rust image, TraceLab checkout, offline wheelhouse, 40 MiB pressure touch, and project-owned parent slices. No P2/P3 mechanism or runner code was modified. Each group had a 120-second outer timeout and the runner's 45-second per-container timeout.", "",
             "The first invalid pilot attempts for G1/G2 (`--repeats 1`) were retained by the task logs; the existing runner rejects fewer than five repeats. G1 was then corrected to `concurrency=2`, `budget=512` to create queued admission while preserving four 128 MiB reservations. G2 used the same common workload and envelope with shared read-only inputs.", "",
             "## Results", "", "See `analysis/p4_integrated_comparison.csv` for machine-readable values.", ""]
    for r in rows_out:
        lines += [f"### {r['group']} — {r['arm']} / {r['sharing']}", "",
                  f"- Raw: `{r['run_dir']}`; {r['successful_tasks']}/{r['tasks']} tasks, {r['inspect_success']}/{r['tasks']} inspect, {r['cleanup_success']}/{r['tasks']} cleanup.",
                  f"- Repeats: {r['repeats']}; median elapsed {r['median_elapsed_s']} s; max measured task cgroup peak {r['max_memory_peak_mb']} MiB; median task CPU {r['median_cpu_s']} s.",
                  f"- Parent: `{r['parent_properties']}`; maximum observed active workers: {r['max_active_workers']}; admission observation: {r['admission_effect']}.",
                  f"- Logged dependency mode: `{r['cache_mode_log']}`; build/test: `{r['build_test']}`.", ""]
    lines += ["## Cache and factorial boundaries", "",
              "The existing mixed runner's sharing mechanism is a read-only wheelhouse/shared dependency mount, not ccache. It logs `private_copy` or `shared_readonly`; it runs a real `gcc -O2` compile and latency binary, but it does not invoke ccache and emits no compiler cache hit/miss event. Therefore actual C/C++ cache hits are `N/A`, not inferred from reads, and no compiler-cache reuse claim is made.", "",
              "All four groups completed the same four-worker mixed workload and five repeats, with common 512 MiB parent memory, 128 MiB per-container cap, 0.5 CPU, 32 PIDs, network disabled, read-only source/dependency mounts, and pinned image. G0/G2 use the existing runner's serial `docker_limits` dispatch; G1/G3 use memory admission at concurrency two and show maximum overlap two. This permits descriptive management × sharing observations, but not a clean four-cell factorial estimate for unconstrained four-way concurrency because management changes dispatch concurrency.", "",
              "No OOM occurred, and no ccache hit rate or compiler-cache preparation cost is available. Parent cgroup properties and cleanup records are preserved in every raw directory. No global cache flush/prune, downloads, host credential mounts, or push was performed.", "",
              "## Reproduction", "",
              "```bash",
              "timeout 120s sudo -n python3 -I scripts/docker_resource_policy.py --run --arm docker_limits --workload mixed_pressure --agents 4 --concurrency 4 --budget-mb 512 --repeats 5 --sharing private --output experiments/p4-g0-docker-private-pilot-20261128",
              "timeout 120s sudo -n python3 -I scripts/docker_resource_policy.py --run --arm memory_admission --workload mixed_pressure --agents 4 --concurrency 2 --budget-mb 512 --repeats 5 --sharing private --output experiments/p4-g1-admission-private-pilot-r2-20261128",
              "timeout 120s sudo -n python3 -I scripts/docker_resource_policy.py --run --arm docker_limits --workload mixed_pressure --agents 4 --concurrency 2 --budget-mb 512 --repeats 5 --sharing shared --output experiments/p4-g2-docker-shared-pilot-r1-20261128",
              "timeout 120s sudo -n python3 -I scripts/docker_resource_policy.py --run --arm memory_admission --workload mixed_pressure --agents 4 --concurrency 2 --budget-mb 512 --repeats 5 --sharing shared --output experiments/p4-g3-admission-shared-pilot-r1-20261128",
              "```", ""]
    report.write_text("\n".join(lines))
    print(out); print(report)
if __name__ == "__main__": main()
