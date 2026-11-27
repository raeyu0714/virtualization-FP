#!/usr/bin/env python3
"""Reproduce the selected P2 export from the supplied normalized archive.
Usage: python3 scripts/analyze_p2.py /path/to/analysis/records.csv OUT_DIR
No benchmark runs; standard library only.
"""
import csv, hashlib, pathlib, re, statistics, sys
from collections import defaultdict

source, dest = map(pathlib.Path, sys.argv[1:3])
digest = hashlib.sha256(source.read_bytes()).hexdigest()
if digest != "a750b24aa31bd209e83c475803975bdc12a602ad1d8d67425fbf32a4e82ef725":
    raise SystemExit("Expected the archived 2026-11-27 records.csv")
dest.mkdir(parents=True, exist_ok=True)
groups = defaultdict(list)
with source.open(newline="") as f:
    for row in csv.DictReader(f):
        if re.search(r"^(?:formal-.*low-r|core-mixed|formal-parent-pressure)", row["experiment"]):
            groups[row["experiment"]].append(row)
fields = "experiment,raw_path,raw_sha256,record_index,arm,task,repeat,status,exit_code,elapsed_seconds,memory_request_mb,configured_cap_mb,configured_swap_mb,budget_mb,cleanup_exit,inspect_exit,queue_seconds".split(",")
out = dest / "policy_tasks.csv"
with out.open("w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
    w.writeheader()
    for name, rows in sorted(groups.items()):
        for r in rows:
            r = dict(r, task=r["workload"])
            for k in ("elapsed_seconds", "queue_seconds"):
                r[k] = f"{round(float(r[k])*1e9)/1e9:.9f}" if r[k] else ""
            w.writerow({k:r[k] for k in fields})
assert len(groups) == 19 and sum(map(len, groups.values())) == 270
assert hashlib.sha256(out.read_bytes()).hexdigest() == "7e4a205859724e2c91d1fbcc48f2ed63720904e654232e0cef9f20037fae436b"
def quantile(values, q):
    a = sorted(values)
    i = (len(a)-1)*q
    k = int(i)
    return a[k]+(a[min(k+1,len(a)-1)]-a[k])*(i-k)
summary_fields = "experiment,arm,task_count,repeat_count,successful,cleanup_exit0,inspect_exit0,budget_mb,configured_cap_mb,configured_swap_mb,task_median_s,task_p95_s,recorded_queue_median_us,recorded_queue_p95_us,min_round_task_median_s,max_round_task_median_s".split(",")
with (dest/"policy_summary.csv").open("w",newline="") as f:
    w=csv.writer(f,lineterminator="\n"); w.writerow(summary_fields)
    for name, rows in sorted(groups.items()):
        e=[round(float(r["elapsed_seconds"])*1e9) for r in rows]
        q=[round(float(r["queue_seconds"])*1e9) for r in rows]
        rounds=sorted({r["repeat"] for r in rows})
        per=[statistics.median([x for x,r in zip(e,rows) if r["repeat"]==j])/1e9 for j in rounds]
        a=rows[0]
        w.writerow([name,a["arm"],len(rows),len(rounds),sum(r["exit_code"]=="0" for r in rows),sum(r["cleanup_exit"]=="0" for r in rows),sum(r["inspect_exit"]=="0" for r in rows),a["budget_mb"],a["configured_cap_mb"],a["configured_swap_mb"],f"{statistics.median(e)/1e9:.6f}",f"{quantile(e,.95)/1e9:.6f}",f"{statistics.median(q)/1e3:.3f}",f"{quantile(q,.95)/1e3:.3f}",f"{min(per):.6f}",f"{max(per):.6f}"])
print("19 groups, 270 task records; normalized archive and output SHA-256 verified")
