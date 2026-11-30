# Final executable source

This directory separates selected, byte-identical research source snapshots from historical logs. `SOURCES.json` records their Git blob identity and origin. The new entry point is packaging only, not a new experimentally validated runtime.

## 1. Controller tests (no Docker, no model calls)

From repository root:

```sh
PYTHONPATH=runtime/scripts python3 -m unittest discover -s runtime/tests -v
```

The seven inherited unit tests were run at c62f9f0. Run them locally after checkout; no new test run is claimed by this packaging commit.

## 2. Adaptive admission benchmark (P6.2)

Linux, systemd, cgroup v2, authorized passwordless sudo for Docker/systemd, exact local ccache image and source revision, populated trusted seed and adequate host headroom are required. Seed is not bundled as a runtime dependency. See [P6.2 reproduction](../experiments/p62-generalization-20261130/REPRODUCIBILITY.md) and [P4 seed report](../experiments/p4-three-new-rounds-20261129/REPORT.md).

```sh
# Read-only preflight: replace the placeholders with your verified local paths.
python3 runtime/run_admission.py --source /path/to/ccache --seed /path/to/seed-cache --output /path/to/new-run --strategy R4 --workload W3
# Explicit authorization of one real run, with external watchdog.
timeout --signal=TERM --kill-after=5s 295s python3 runtime/run_admission.py --source /path/to/ccache --seed /path/to/seed-cache --output /path/to/new-run --strategy R4 --workload W3 --execute
```

R1=Fixed-2, R3=Full-cap, R4=historical reservation + feedback. W1=AAAA, W2=BBBB, W3=ABAB. Profile is valid only in the pinned warm-cache experiment context. The wrapper rejects a different seed; this is a packaging preflight, not an experimentally validated cache-aware estimator. Use the original experiment checkpoints for cold-cache and unknown-task reproduction. Never interpret absence of new admissions as stopping active processes.

## 3. Four-role model demo (P5)

`sandbox/source/` contains the exact previously executed three-source version. It requires the original Desktop wheelhouse, Requests checkout and wheels, authorized host-side model gateway configuration, Claude CLI, pinned Python image, and sudo. See [P5 reproduction](../experiments/p5-e2e-acceptance-20261130/REPRODUCIBILITY.md). On the original configured host, after verifying those prerequisites and with explicit permission to consume model resources:

```sh
timeout --signal=TERM --kill-after=15s 650s python3 runtime/sandbox/source/e6_parallel_demo.py --output /path/to/new-demo --timeout 240
```

This demo does not set a common cgroup parent; the P6 resource experiment is a separate executable path. Generic handoff routes and non-atomic multi-file delivery remain limitations. Do not expose host credentials to containers.

## 4. Evidence and scope

`../experiments/` is immutable historical evidence including failed attempts, checkpoint source copies and raw logs. `../fixtures/` contains small input patches. `../results/` contains selected summary CSVs. The packaging entry point has not been tested on the original Desktop in this reorganization. No runtime installation or dependency downloads are performed automatically.
