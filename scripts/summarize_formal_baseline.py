#!/usr/bin/env python3
"""Summarize a completed formal baseline JSONL into per-cell medians."""
from __future__ import annotations

import argparse
import csv
import json
import pathlib
import statistics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=pathlib.Path)
    parser.add_argument("output", type=pathlib.Path)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.results.read_text().splitlines() if line.strip()]
    groups = {}
    for row in rows:
        if not row["correctness"]:
            raise SystemExit(f"refusing to summarize failed row: {row['arm']}/{row['workload']}/{row['repeat']}")
        groups.setdefault((row["arm"], row["workload"]), []).append(row)
    fields = [
        "arm", "operation", "n", "operation_runtime_median_s", "startup_median_s",
        "cgroup_cpu_time_median_us", "cgroup_memory_peak_median_bytes",
        "io_stat_available_n", "io_stat_unavailable_n", "io_stat_devices",
    ]
    with args.output.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for (arm, operation), cell in sorted(groups.items()):
            io_values = [row["cgroup"].get("io_stat") for row in cell]
            available = [value for value in io_values if isinstance(value, str) and "rbytes=" in value]
            devices = sorted({line.split()[0] for value in available for line in value.splitlines() if line.strip()})
            writer.writerow({
                "arm": arm,
                "operation": operation,
                "n": len(cell),
                "operation_runtime_median_s": f"{statistics.median(row['operation_runtime_seconds'] for row in cell):.9f}",
                "startup_median_s": f"{statistics.median(row['startup_seconds'] for row in cell):.9f}",
                "cgroup_cpu_time_median_us": f"{statistics.median(row['cgroup']['cpu_time_usec'] for row in cell):.1f}",
                "cgroup_memory_peak_median_bytes": f"{statistics.median(row['cgroup']['memory_peak_bytes'] for row in cell):.1f}",
                "io_stat_available_n": len(available),
                "io_stat_unavailable_n": len(cell) - len(available),
                "io_stat_devices": ";".join(devices) if devices else "unavailable",
            })


if __name__ == "__main__":
    main()
