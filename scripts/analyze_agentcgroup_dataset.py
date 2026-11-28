#!/usr/bin/env python3
"""Inventory and summarize every AgentCgroup resources.json without dropping rows."""
from __future__ import annotations
import argparse, collections, csv, datetime as dt, hashlib, json, math, pathlib, re, statistics

UNITS = {"b": 1, "kb": 1000, "mb": 1_000_000, "gb": 1_000_000_000,
         "kib": 1024, "mib": 1024**2, "gib": 1024**3}

def parse_memory(sample):
    text = str(sample.get("mem_usage", "")).split("/")[0].strip().lower()
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*(b|kb|mb|gb|kib|mib|gib)?", text)
    if not match:
        raise ValueError(f"invalid mem_usage: {text!r}")
    return float(match.group(1)) * UNITS[match.group(2) or "b"]

def sample_epoch(sample):
    if isinstance(sample.get("epoch"), (int, float)):
        return float(sample["epoch"])
    return dt.datetime.fromisoformat(sample["timestamp"]).timestamp()

def analyze(path):
    raw = path.read_bytes(); digest = hashlib.sha256(raw).hexdigest()
    row = {"path": str(path), "sha256": digest, "bytes": len(raw),
           "category": path.relative_to(DATA).parts[0], "valid": False,
           "schema": "", "sample_count": 0, "terminal_zero": False, "error": ""}
    try:
        data = json.loads(raw); row["schema"] = type(data).__name__ + ":" + ",".join(sorted(data) if isinstance(data, dict) else [])
        samples = data.get("samples") if isinstance(data, dict) else None
        if not isinstance(samples, list): raise ValueError("samples is not a list")
        row["sample_count"] = len(samples)
        if samples:
            row["terminal_zero"] = parse_memory(samples[-1]) == 0
        points = sorted((sample_epoch(s), parse_memory(s)) for s in samples)
        row["summary"] = data.get("summary")
        vals = [v for _, v in points]
        row.update({"duration_s": points[-1][0]-points[0][0] if len(points)>1 else 0.0,
                    "mean_bytes": statistics.fmean(vals) if vals else None,
                    "peak_bytes": max(vals) if vals else None,
                    "peak_mean": max(vals)/statistics.fmean(vals) if vals and statistics.fmean(vals) else None})
        intervals = [(t1-t0, abs(v1-v0)) for (t0,v0),(t1,v1) in zip(points, points[1:]) if t1>t0]
        elapsed = sum(d for d,_ in intervals)
        row["change_rate_bps"] = sum(x for _,x in intervals)/elapsed if elapsed else 0.0
        # A burst is a >100 MiB absolute change between adjacent valid samples.
        row["burst_count"] = sum(x > 100*1024**2 for _,x in intervals)
        row["burst_frequency_per_min"] = row["burst_count"]/(row["duration_s"]/60) if row["duration_s"] else 0.0
        # Sampled-level area under curve (trapezoids); not allocations or cumulative allocation volume.
        row["accumulation_byte_seconds"] = sum(((v0+v1)/2)*(t1-t0) for (t0,v0),(t1,v1) in zip(points,points[1:]) if t1>t0)
        row["samples"] = samples
        row["valid"] = True
    except Exception as exc:
        row["error"] = f"{type(exc).__name__}: {exc}"
    return row

def main():
    global DATA
    ap=argparse.ArgumentParser(); ap.add_argument("--data",type=pathlib.Path,required=True); ap.add_argument("--output",type=pathlib.Path,required=True); ap.add_argument("--overwrite",action="store_true")
    a=ap.parse_args(); DATA=a.data.resolve(); out=a.output.resolve()
    if out.exists() and any(out.iterdir()) and not a.overwrite:
        raise SystemExit("output must be empty; pass --overwrite only to regenerate this analysis")
    out.mkdir(parents=True,exist_ok=True)
    records=[analyze(p) for p in sorted(DATA.rglob("resources.json"))]
    hashes=collections.defaultdict(list)
    for r in records: hashes[r["sha256"]].append(r["path"])
    for r in records: r["duplicate_paths"]=hashes[r["sha256"]]
    fields=["path","sha256","bytes","category","valid","schema","sample_count","duration_s","mean_bytes","peak_bytes","peak_mean","change_rate_bps","burst_count","burst_frequency_per_min","accumulation_byte_seconds","terminal_zero","error"]
    with (out/"stats.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows({k:r.get(k) for k in fields} for r in records)
    (out/"inventory.json").write_text(json.dumps([{k:v for k,v in r.items() if k!="samples"} for r in records],indent=2)+"\n")
    # Every trace is retained; weighted aggregates pool samples, not per-file summary means.
    usable=[r for r in records if r["valid"] and r.get("samples")]
    samples=[(sample_epoch(s),parse_memory(s),r["path"]) for r in usable for s in r["samples"]]
    category=collections.defaultdict(list)
    for r in usable: category[r["category"]].extend(parse_memory(s) for s in r["samples"])
    distributions={}
    for key,vals in [("all",[v for _,v,_ in samples]),*category.items()]:
        sv=sorted(vals)
        distributions[key]={"sample_count":len(sv),"weighted_mean_bytes":statistics.fmean(sv) if sv else None,
                            "p50_bytes":sv[(len(sv)-1)//2] if sv else None,"p90_bytes":sv[math.ceil(.9*len(sv))-1] if sv else None,
                            "p99_bytes":sv[math.ceil(.99*len(sv))-1] if sv else None,"max_bytes":max(sv) if sv else None}
    (out/"distributions.json").write_text(json.dumps(distributions,indent=2)+"\n")
    # Exclude replay/minimal motivation artifacts from workload representatives only;
    # retain every file and all parsed metrics in the inventory and distributions.
    excluded_categories={"replays","branchfs_motivation"}
    eligible=[r for r in usable if r.get("peak_bytes") is not None
              and r["category"] not in excluded_categories
              and r["sample_count"] >= 30 and r["duration_s"] >= 20]
    bmax=max((r["burst_frequency_per_min"] for r in eligible),default=0) or 1
    stable=min(eligible,key=lambda r:(r["burst_frequency_per_min"],r["change_rate_bps"],r["peak_bytes"],r["path"]))
    bursty=min(eligible,key=lambda r:(-r["burst_frequency_per_min"],-r["change_rate_bps"],r["path"]))
    high=min(eligible,key=lambda r:(-r["peak_bytes"],r["path"]))
    picked={stable["path"],bursty["path"],high["path"]}
    mixed_pool=[r for r in eligible if r["path"] not in picked]
    mixed=min(mixed_pool,key=lambda r:(-(r["peak_bytes"]*(1+r["burst_frequency_per_min"]/bmax)),r["path"]))
    selectors={"stable":stable,"bursty":bursty,"high_memory":high,"mixed":mixed}
    chosen={k:r["path"] for k,r in selectors.items()}
    candidates=sorted(eligible,key=lambda r:(r["path"]))
    with (out/"candidates.csv").open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["path","sha256","category","sample_count","duration_s","mean_bytes","peak_bytes","peak_mean","change_rate_bps","burst_count","burst_frequency_per_min","accumulation_byte_seconds","terminal_zero","selected_roles"]);w.writeheader()
        for r in candidates:
            roles=",".join(k for k,v in chosen.items() if v==r["path"])
            w.writerow({**{k:r.get(k) for k in w.fieldnames if k!="selected_roles"},"selected_roles":roles})
    (out/"representatives.json").write_text(json.dumps({k:next(r for r in records if r["path"]==v) for k,v in chosen.items()},indent=2)+"\n")
    summary={"files":len(records),"valid":sum(r["valid"] for r in records),"invalid":sum(not r["valid"] for r in records),"terminal_zero":sum(r["terminal_zero"] for r in records),"unique_hashes":len(hashes),"duplicate_groups":{h:p for h,p in hashes.items() if len(p)>1},"categories":dict(collections.Counter(r["category"] for r in records)),"distributions":distributions,"representative_paths":chosen}
    (out/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps({k:summary[k] for k in ("files","valid","invalid","terminal_zero","unique_hashes","representative_paths")},indent=2))
if __name__=="__main__":main()
