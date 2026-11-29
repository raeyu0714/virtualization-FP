# Reproducibility record

- Runner: `experiments/p431-pressure-stage/scripts/p43_workload_adapter_20261129.py` (modified only for unique output path, requested 2432/2048 MiB defaults, and private-cache boolean correction).
- Supporting policy and cgroup measurement: `scripts/docker_resource_policy.py`, `scripts/cgroup_metrics.py`; regression command `python3 -I -m pytest -q experiments/p431-pressure-stage/scripts/tests` → 18 passed.
- Source revision, pinned image, seed path/hash, flags, patch identity, fixed task ordering, cgroup telemetry and cleanup evidence are in each preserved manifest/result.
- Pilot runs: `20261129T221854-66ec4d17` (first configuration failure) and `20261129T222021-9c9f9389` (retry; cache ownership/verified OOM failure). Do not treat either as a successful workload batch.
- Existing G2 calibration directory `experiments/p431-g2-pilot-live-20261129/20261129T213154-248e4cde` is excluded from factorial analysis because it used parent/child 4096/4096 MiB.
- The retry had parent 2432 MiB, child 2048 MiB, CPU 4, concurrency 4, swap 0. Cache preparation is per worker and recorded; seed hash unchanged.
