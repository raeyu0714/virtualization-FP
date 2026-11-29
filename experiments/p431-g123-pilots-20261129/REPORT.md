# G1/G2/G3 pilots and four-group comparison

## Scope and provenance

One sequential pilot each for G1, G2, G3; no G0 rerun. G0 is the previously recorded `db857f8` pilot `20261129T225714-f77152c8`. The G1/G2/G3 runner files were copied verbatim from `db857f8`, not an older Desktop runner: adapter SHA-256 `26f91df5154a7b235cfce98975056691c242e0420c8ba04f310b043f9f9aba83`, policy `6d6f04b5ad283320acc6f5143516c8c3aca196077c92553674fea180ac8acd0d`, metrics `d3e29fab6735d02f02c5157f71a8bfca499d124c5fc1782015a25ec2509e8647`; remote staging hashes matched before launch. Commands and exit codes are in `runner/`, exact source files in the `db857f8` experiment directory.

All groups use worker UID/GID 65534:65534, parent 2432 MiB, child 2048 MiB, four CPU parent/child, zero swap, max concurrency 4, same source/image/flags/patches/seed. Parent `cpu.max=400000 100000` and memory/swap values were read before each batch, and child controls and ancestry checked. G1/G2/G3 all report protocol valid. Probe stdout confirms private cache create/update/delete for every existing directory and shared-cache read plus denied write for each respective worker, after isolation verification. Every before/after seed content hash matches; named containers, private workspaces and parent slices cleaned. No unrelated container was touched.

## Results — one batch per group

- G0 fixed/private: 2/4 workers succeeded; two true OOM; 61.623 s; max worker-interval concurrency 4; parent kernel memory.peak 2,550,136,832 B.
- G1 admission/private: 4/4 succeeded; no OOM; 197.376 s; maximum interval concurrency 1, maximum simultaneous reservation 2048 MiB <= 2432 MiB; parent memory.peak 1,237,168,128 B.
- G2 fixed/shared: 2/4 succeeded; A1 and B2 true OOM; 72.249 s; max interval concurrency 4; parent memory.peak 2,550,136,832 B.
- G3 admission/shared: 4/4 succeeded; no OOM; 195.959 s; max interval concurrency 1, maximum simultaneous reservation 2048 MiB <= 2432 MiB; parent memory.peak 1,219,833,856 B.

All killed workers have positive child `memory.events.oom_kill` deltas and Docker `OOMKilled=true`; negative build output retained. No `Permission denied` appears in worker phase logs. Admission serializes because two 2048 MiB reservations exceed the common 2432 MiB budget. Fixed arms deliberately allow 8192 MiB aggregate reservations against the common 2432 MiB parent; this is overcommit, not admission. Queue, throughput, CPU/throttling, cache hit/miss and sampled parent fields are in `comparison.csv`; raw parent snapshots include PSI. Concurrency is computed from launch-to-finish worker intervals, which include setup and cleanup and do not by themselves prove build overlap.

Cache counts for G0 and G2 cover **only the two successful workers** (killed-worker hit/miss N/A); do not compare their aggregate cache counts as though all four were measured. G1/G3 each recorded 412 hits and 52 misses across 464 cacheable calls. CTest output logs preserve separately listed skipped tests. Parent memory.peak is cumulative cgroup kernel peak, not build-only peak. Sampling intervals differ from nominal 250 ms: median 0.260–0.276 s by batch.

These are single pilots, not a replicated 2x2 factorial analysis; no statistical significance, causal interaction or general superiority can be inferred. Admission showed no OOM here but longer makespan and queueing; fixed showed two OOMs in each arm. Workload mix, scheduling and OOM survivor selection limit direct hit-rate and throughput comparisons. Existing G0 was run earlier; all groups use the same runner files, though natural host conditions vary.

## Reproducibility and remaining evidence

`analyze.py` independently recomputes intervals, reservation sums, worker success, OOM child deltas, cache denominators and summary rows from the unmodified manifests/logs; asserts isolation/probes/seed/cleanup and admission budget, writes `comparison.csv`. Read `analysis.stdout` and original manifests for raw values. Per-worker logs and metrics are retained under `live/`. The original G0 artifact remains in `experiments/p431-final-g0-20261129/live/20261129T225714-f77152c8/` and is referenced rather than copied. No formal repeated factorial evaluation was performed.
