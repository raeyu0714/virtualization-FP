# P4.3 runner changes and G0 pilot

Baseline `aff7352`. One real single-worker validation and one high-pressure G0 batch were run. All times are bounded inside the original 15-minute window; no G0 retry. The single-worker run is a separate validation and is not a factorial observation.

## Result

G0 `20261129T225714-f77152c8` manifest reports `protocol_valid=true` and `workload_success=false`, with 4 worker-interval maximum concurrency and 61.62 s elapsed. A1/A2 completed build, stats and CTest (0 failures out of 53; skipped tests separately listed in raw CTest logs). Each had 114 hits and 2 misses out of 116 cacheable calls. B1/B2 builds failed: each has child cgroup `oom_kill=1` and Docker `OOMKilled=true`, with compiler killed-signal evidence; cache stats and CTest for these workers are N/A. Parent `memory.events` reports oom=29, oom_kill=2. OOMs are valid adverse outcomes, not infrastructure failures. No `Permission denied` occurred in these worker logs.

Parent cpu.max `400000 100000`, memory.max 2,550,136,832 bytes (2432 MiB) and swap 0 were read back before dispatch. Each child verified 2048 MiB, 4 CPU and zero swap under the parent. All private cache directories passed create/append/read/delete in the actual 65534:65534 worker containers. The seed hashes matched before and after, all four container/workspace cleanup checks passed and parent was removed. Parent cumulative kernel memory.peak was 2,550,136,832 bytes; 236 sampled snapshots retained. These interval-based concurrency figures include startup/cleanup, not just build overlap. This is one pilot, not a statistical comparison.

Validation `20261129T225557-7f098742`: single worker exit 0, build/stats/CTest each exit 0, three nonempty metrics files persisted through container stdout before CTest; 114/116 hits, 2 misses. Full CTest output, including skips, retained.

## Changes and limits

Metrics are read with `docker exec ... cat` redirected to host-owned files instead of host reads of container-created files. Worker and batch exceptions record full traceback. Every configuration uses `--user 65534:65534`; private-mode probe covers all existing directories. Shared-mode code now tests reading an existing cache file and rejects writes. Strategy acceptance uses worker intervals: fixed checks the concurrency ceiling; admission checks the same ceiling plus the sum of the dispatcher's per-task reservation_mb against the budget. 23 offline tests passed, including synthetic fixed/admission budget and OOM-vs-infrastructure cases.

**Not fully validated:** the shared-mode branch and admission strategy have not been run end-to-end against real workloads; no G1/G2/G3 benchmark was authorized. A post-G0 attempt to run a bounded read-only shared probe failed at local shell parsing (exit 2), before Docker executed; it is preserved as `shared-probe.*` and was not retried because a valid G0 had already triggered the stop condition. Thus do not interpret the code change or synthetic tests as proof that real shared/admission arms work. `shared-probe.py` is an unexecuted diagnostic proposal, not evidence.

Original manifests/logs are unmodified, with single and G0 outputs under `live/`; command lines and exit codes under `runner/`; exact adapter diff against `aff7352` is `adapter.diff`. The runner returned 0 for valid protocol even though workload_success=false, as required to distinguish OOM outcome from invalidity.
