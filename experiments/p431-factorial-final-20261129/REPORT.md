# P4.3 final factorial evaluation

## Completion and protocol

Completed 20 distinct valid batches: five each of G0/G1/G2/G3, including the four earlier validated pilots and 16 newly executed batches. The fixed `db232ff` runner/dependencies, workload, resource shape and isolation were not edited. Additional batch order rotated: G0-G1-G2-G3; G1-G2-G3-G0; G2-G3-G0-G1; G3-G0-G1-G2. Initial pilots were earlier and not included in that rotation; this creates a time-order limitation. Each new batch was independently checked before the next. No infrastructure failures were observed. True OOMs were retained, not rerun. Longest observed batch was 197.42 s (<300 s). All recorded seed hashes match and all project container/workspace/parent cleanup checks passed; independent final Docker/systemd readback showed no experiment containers or active slices. End-of-experiment hashes of all frozen modules match their baseline.

Common parent 2432 MiB / 4 CPU, child 2048 MiB / 4 CPU, zero swap; UID/GID 65534:65534; concurrency ceiling 4. Each private cache probe checked all existing directories for create/write/update/delete; each shared probe read data and rejected writes. Memory admission reserved 2048 MiB per worker against 2432 MiB, yielding worker-interval max concurrency 1; fixed concurrency deliberately allowed four reservations to overcommit the parent. OOM classification requires child cgroup oom_kill increment plus Docker OOMKilled evidence in every new failed worker. G0/G2 lost workers but are valid adverse results, not infrastructure failures.

## Results

Median [IQR] values below treat **batch** as the independent observation; n=5 each. Worker success/OOM counts use 20 workers per group. Throughput is successful workers divided by batch makespan, then summarized across batches.

- **G0 fixed/private:** 10/20 workers succeeded, 10 OOM, five OOM batches. Makespan 62.33 [10.07] s; successful throughput 0.03209 [0.00456] workers/s; parent memory.peak 2,550,136,832 B.
- **G1 admission/private:** 20/20 succeeded, zero OOM. Makespan 197.06 [0.32] s; throughput 0.02030 [0.000033] workers/s; parent memory.peak 1,237,315,584 B.
- **G2 fixed/shared:** 8/20 succeeded, 12 OOM, five OOM batches. Makespan 60.78 [16.66] s; throughput 0.02768 [0.00969] workers/s; parent memory.peak 2,550,136,832 B.
- **G3 admission/shared:** 20/20 succeeded, zero OOM. Makespan 195.96 [0.16] s; throughput 0.02041 [0.000016] workers/s; parent memory.peak 1,219,833,856 B.

The fixed arms finish earlier partly because OOM workers stop early; makespan and survivor throughput must not be interpreted as equivalent completed-work performance. Admission is associated here with full completion but longer queueing. Under this overcommit setting, neither cache mode eliminated fixed-concurrency OOM. These results are specific to the chosen workload, limits and five batches.

The median batch P50/P95 end-to-end worker latency is respectively G0 41.23/61.88 s, G1 114.85/188.47 s, G2 40.51/60.36 s, G3 114.12/187.37 s; includes queueing, setup and cleanup, and includes OOM-terminated workers. Median parent memory PSI `some` cumulative-stall deltas were 0.005846 s, 0 s, 0.006220 s, 0 s respectively; full PSI and IQR are in `summary.csv`. Parent memory.peak is cumulative cgroup peak, not build-only peak.

Median sum of per-worker cache prep time was G0 0.8965 s, G1 0.2382 s, G2 0.00000076 s, G3 0.00000121 s. This is sum of worker intervals, not elapsed critical-path cost; shared's timer does not include creating the original seed. Private cache copy logical sizes totaled 13,215,556 B/batch for G0/G1; shared adds zero private-copy bytes, not zero shared-cache storage. Logical byte counts do not establish exclusive physical disk allocation.

## Statistical interpretation

As descriptive contrasts of the four group *medians*, admission's average makespan contrast is +134.96 s, sharing's average contrast is -1.33 s, and the difference-in-differences is +0.45 s. These are not fitted causal effects or significance tests: n=5, the initial pilots were at earlier times, and OOM-induced early termination changes the meaning of makespan. IQR and each independent batch are retained; no confidence interval or inferential claim is asserted. See `summary.csv` and `comparison.csv` for all requested metrics and `raw_results.csv` for each batch.

`workers.csv` identifies all 80 outcomes and labels unavailable killed-worker cache hit/miss as N/A (22/22 OOM workers); all 58 successful workers have stats. Survivor-only cache data must not be treated as complete four-worker cache data. CTest skip details remain in raw logs. `live/` contains byte-verified copies of the 16 new runs; prior pilots are referenced at their already committed paths. `analyze.py` regenerates tables, and `REPRODUCIBILITY.md` documents quantiles, latency boundaries, and exact command; `remote/status.json`, raw per-batch stdout/stderr, source manifests and cgroup time series preserve audit evidence.
