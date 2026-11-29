# P4.3 high-pressure factorial — stopped at pilot

**Status:** Stopped on the first G0 pilot infrastructure failure; no formal repetitions, G1/G3 pilots, or G2 factorial batch were started. Workload stop deadline: 2026-11-30 00:09:38 CST; total deadline: 00:14:38 CST.

## Attempted G0

- Batch `20261129T221854-66ec4d17` failed: ccache rejected `CCACHE_READONLY=false`. All workers exited 1; no OOM; cgroup and scoped cleanup verified. This batch is preserved as the initial error.
- One targeted fix omitted `CCACHE_READONLY` for private writable caches; tests: `18 passed`.
- The one permitted G0 retry, `20261129T222021-9c9f9389`, is protocol-invalid and workload-failed. Build logs show private cache writes denied under `/cache` for root-owned seed files (for example A1/B1); B2 was also killed by verified OOM (`OOMKilled=true`, child `memory.events oom_kill=1`; cgroup parent OOM recorded in system journal). Not inferred from exit status. This is an infrastructure/measurement pilot failure; stop rule applied.
- Cleanup: all 8 containers absent; worker source/work/private cache removed; parent slices inactive/absent. Seed before/after SHA256 matches `897680c502c11384b295ac9d7e721ceeb11c6ad7a15bae0191722231275d351e`.

## Limits and provenance

Retry used requested parent 2432 MiB, child 2048 MiB, 4 CPUs per child, concurrency 4, zero swap; image pinned to `sha256:28c37cb05fcdcde295188ac7ac674bb98ee7c8048b4e9fd0e28045b8edd224ff`; source revision `14cda36b68ca5df18f78837e2f0a771009bdbb53`; identical task order A1,A2,B1,B2 and seed hash recorded in manifests. Parent limits and cleanup verified. No malloc/artificial pressure or host global cache/swap changes.

## Prior G2 calibration

Not counted: the earlier 4096/4096 MiB shared-readonly pilot is not the requested configuration. Separately, `cb5957a` is the later 2432/2048 MiB high-pressure G2 calibration with two verified OOM-affected workers. Its exact equivalence to this factorial runner and full requested metrics has not been established, so it remains calibration and is not counted as a formal batch.

## Analysis

No valid independent factorial batches; medians, IQR, factor effects, interaction, and significance are N/A. See `raw_results.csv`, `summary.csv`, and `comparison.csv`; full per-worker logs, manifests, and cgroup samples are retained under each run directory.
