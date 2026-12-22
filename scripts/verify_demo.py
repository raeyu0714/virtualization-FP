"""Audit raw demo evidence and summarize each configuration."""
import csv
import json
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from demo import MATRIX, MIB, reserve


def read(path):
    return json.loads(path.read_text())


def audit(folder, repeats):
    config = read(folder/"profile.json")
    with (folder/"summary.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != repeats*len(MATRIX):
        raise ValueError(f"expected {repeats*len(MATRIX)} batches, got {len(rows)}")
    for index, row in enumerate(rows):
        rep, experiment = divmod(index, len(MATRIX))
        policy, workload, cache = MATRIX[experiment]
        batch = folder/f"R{rep+1}E{experiment+1}"
        result = read(batch/"result.json")
        parent = read(batch/"parent.json")
        workers = result["workers"]
        reservations = result["reservations"]
        checks = [
            row["repeat"] == str(rep+1), row["experiment"] == f"E{experiment+1}",
            (row["policy"], row["workload"], row["cache"]) == (policy, workload, cache),
            all(str(v) == row[k] for k,v in result["summary"].items()),
            config["identity"] == result["identity"], config["deadline"] == result["deadline"],
            parent["memory_max_bytes"] == 2432*MIB, parent["memory_swap_max_bytes"] == 0,
            parent["memory_events"]["oom_kill"] == int(row["kills"]),
            round(parent["memory_peak_bytes"]/MIB,1) == float(row["peak"]),
            len(workers) == len(workload), int(row["timeout"]) == 0,
            {w["task"] for w in workers} == {f"{v}{i}" for i,v in enumerate(workload,1)},
            sum(w["status"]=="ok" for w in workers) == int(row["passed"]),
        ]
        for w in workers:
            name = w["task"]
            detail = read(batch/f"{name}.json")
            log = (batch/f"{name}.log").read_text(errors="replace")
            checks.extend([
                reservations[name] == reserve(policy, name[0], cache, config["profile"]),
                detail["memory_max_bytes"] == 2048*MIB, detail["memory_swap_max_bytes"] == 0,
                detail["memory_events"]["oom_kill"] == w["kills"],
                detail["memory_peak_bytes"]/MIB == w["peak"],
                w["status"] in {"ok", "oom"},
            ])
            if w["status"] == "ok":
                checks.extend([w["rc"] == 0, "100% tests passed" in log,
                               w["hits"]+w["misses"] > 0, (w["hits"] > 0) == (cache == "warm")])
            else:
                checks.append(w["kills"] > 0)
        with (batch/"frames.jsonl").open() as stream:
            frames = [json.loads(line) for line in stream]
        checks.extend([frames[-1]["reserved"] == 0, frames[-1]["kills"] == int(row["kills"]),
                       max(f["reserved"] for f in frames) <= 2304])
        for f in frames:
            active = [s.split()[0] for s in f["tasks"] if s.endswith(" running")]
            if sum(reservations[n] for n in active) != f["reserved"]:
                raise ValueError(f"{batch} reservation mismatch at {f['t']}")
        if not all(checks):
            raise ValueError(f"{batch} failed checks {[i for i,v in enumerate(checks) if not v]}")
    for i, (policy, workload, cache) in enumerate(MATRIX):
        group = rows[i::len(MATRIX)]
        print(f"E{i+1} {policy:12} {workload} {cache}",
              f"{sum(int(r['passed']) for r in group)}/{4*repeats} passed",
              f"{sum(int(r['kills']) for r in group)} OOM kills",
              f"median {median(float(r['seconds']) for r in group):.1f}s")


if __name__ == "__main__":
    audit(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv)>2 else 3)
