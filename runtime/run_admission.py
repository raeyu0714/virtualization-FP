#!/usr/bin/env python3
"""Explicit, single-batch entry point for the archived P6.2 warm-cache runner.
No runs on import or --check. Does not execute the cold-cache failure case.
"""
import argparse
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "scripts"))

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=pathlib.Path, required=True, help="Local pinned ccache git checkout with required dependencies")
    p.add_argument("--seed", type=pathlib.Path, required=True, help="Trusted populated read-only seed directory")
    p.add_argument("--output", type=pathlib.Path, required=True, help="Fresh output directory; not an experiment archive")
    p.add_argument("--strategy", choices=["R1","R3","R4"], default="R4")
    p.add_argument("--workload", choices=["W1","W2","W3"], default="W3")
    p.add_argument("--execute", action="store_true", help="Explicitly authorize one real bounded batch")
    args = p.parse_args()
    import p61_runner as runner
    a = runner.a
    source, seed, out = (x.resolve() for x in (args.source,args.seed,args.output))
    if not source.is_dir() or not seed.is_dir() or out.exists():
        p.error("source/seed must exist and output must be fresh")
    if source == seed or source in seed.parents or seed in source.parents or source in out.parents or seed in out.parents:
        p.error("source, seed and output must be disjoint")
    if out in source.parents or out in seed.parents:
        p.error("output must not contain source or seed")
    if subprocess.check_output(["git","-C",str(source),"rev-parse","HEAD"],text=True).strip() != a.REV:
        p.error("source revision mismatch")
    if a.tree_hash(seed) != "897680c502c11384b295ac9d7e721ceeb11c6ad7a15bae0191722231275d351e":
        p.error("trusted warm seed hash mismatch; cold/unknown cache is not supported by this profile")
    a.BASE=source
    a.SEED=seed
    a.PATCHDIR=HERE.parent/"fixtures"/"patches"
    a.OUT=out
    print(f"Verified source and warm seed; strategy={args.strategy} workload={args.workload}; parent 2432 MiB / 4 CPU",flush=True)
    if not args.execute:
        return 0
    if subprocess.check_output(["sudo","-n","docker","image","inspect",a.IMAGE,"--format","{{.Id}}"],text=True).strip() != a.IMAGE:
        p.error("pinned local image mismatch")
    if not pathlib.Path("/sys/fs/cgroup/cgroup.controllers").is_file():
        p.error("cgroup v2 required")
    if out.exists():
        p.error("output already exists")
    sys.argv=[sys.argv[0],"--strategy",args.strategy,"--workload",args.workload]
    return runner.main()

if __name__ == "__main__":
    raise SystemExit(main())
