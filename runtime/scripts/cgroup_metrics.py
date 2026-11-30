#!/usr/bin/env python3
"""Read-only cgroup-v2 resource snapshot and delta sampler for one scope."""
from __future__ import annotations
import argparse
import json
import pathlib
import time


def _key_values(path):
    out = {}
    try:
        for line in path.read_text().splitlines():
            fields = line.split()
            if len(fields) >= 2:
                try: out[fields[0]] = int(fields[1])
                except ValueError: continue
    except OSError:
        pass
    return out


def _scalar(path):
    try:
        text = path.read_text().strip()
        return None if text == "max" else int(text)
    except (OSError, ValueError):
        return None


def snapshot(root: pathlib.Path):
    root = root.resolve(strict=True)
    if not (root / "cgroup.controllers").is_file():
        raise ValueError(f"not a cgroup-v2 directory: {root}")
    result = {"timestamp": time.time(), "path": str(root)}
    for name in ("memory.current", "memory.peak", "memory.max", "memory.swap.current", "memory.swap.max",
                 "pids.current", "pids.max"):
        key = name.replace(".", "_")
        value = _scalar(root / name)
        if name.startswith("memory.") and name.endswith(("current", "peak", "max")):
            key += "_bytes"
        elif name.startswith("memory.swap."):
            key += "_bytes"
        result[key] = value
    result["cpu_stat"] = _key_values(root / "cpu.stat")
    result["memory_stat"] = _key_values(root / "memory.stat")
    result["memory_events"] = _key_values(root / "memory.events")
    result["pids_events"] = _key_values(root / "pids.events")
    io = {}
    try:
        for line in (root / "io.stat").read_text().splitlines():
            fields = line.split(); dev = fields[0]
            io[dev] = {k: int(v) for item in fields[1:] if "=" in item for k, v in [item.split("=",1)] if v.isdigit()}
    except OSError:
        pass
    result["io_stat"] = io
    for category in ("cpu", "memory", "io"):
        pressure = {}
        try:
            for line in (root / f"{category}.pressure").read_text().splitlines():
                fields = line.split()
                if fields: pressure[fields[0]] = {k: float(v) if "." in v else int(v) for item in fields[1:] for k,v in [item.split("=",1)]}
        except (OSError, ValueError):
            pass
        result[f"{category}_pressure"] = pressure
    return result


def delta(before, after):
    """Counter differences only; gauges are intentionally excluded."""
    output = {}
    for group in ("cpu_stat", "memory_events", "pids_events"):
        output[group] = {k: after.get(group, {}).get(k, 0)-before.get(group, {}).get(k, 0)
                         for k in set(before.get(group, {})) | set(after.get(group, {}))}
    io = {}
    for dev in set(before.get("io_stat", {})) | set(after.get("io_stat", {})):
        b, a = before.get("io_stat", {}).get(dev, {}), after.get("io_stat", {}).get(dev, {})
        io[dev] = {k: a.get(k,0)-b.get(k,0) for k in set(a)|set(b)}
    output["io_stat"] = io
    output["memory_current_change_bytes"] = after.get("memory_current_bytes") - before.get("memory_current_bytes") if after.get("memory_current_bytes") is not None and before.get("memory_current_bytes") is not None else None
    return output


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument("cgroup",type=pathlib.Path); ap.add_argument("--interval",type=float,default=1.0); ap.add_argument("--samples",type=int,default=2); ap.add_argument("--output",type=pathlib.Path,required=True)
    a=ap.parse_args()
    if a.interval<=0 or a.samples<1 or a.samples>3600: ap.error("invalid sampling bounds")
    rows=[]; previous=None
    for _ in range(a.samples):
        current=snapshot(a.cgroup)
        rows.append({"snapshot":current,"delta_from_previous":delta(previous,current) if previous else None})
        previous=current
        if len(rows)<a.samples: time.sleep(a.interval)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text("".join(json.dumps(r,sort_keys=True)+"\n" for r in rows))
    print(json.dumps({"samples":len(rows),"output":str(a.output)}))
if __name__=="__main__": main()
