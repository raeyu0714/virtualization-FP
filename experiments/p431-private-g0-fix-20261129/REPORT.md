# Private-warm G0 high-pressure pilot — 2026-11-29

## Outcome

One G0 batch was dispatched; no retry or other group was started. The run is **protocol-invalid and workload-failed**, not a successful G0. Stop rule applied after this single batch.

Run ID: `20261129T223559-840fd344`  
Batch: `fixed_concurrency-private_warm`  
Runner exit code: `1`

## Scoped fix and preflight

The isolated adapter copy (`scripts/p43_workload_adapter_20261129.py`) makes one targeted permission correction: recursively set ownership of each copied private cache to the pinned image's default worker identity, `65534:65534` (`nobody:nogroup`); the seed and project were not changed. It checks create/delete operations in populated nested cache directories as that UID, and omits `CCACHE_READONLY` for `private_warm` while retaining `CCACHE_READONLY=true` for shared-readonly. Existing `docker_resource_policy.py` dispatch and `cgroup_metrics.py` were copied unchanged (SHA-256 matches recorded in `source-diff.txt`).

All four worker-identity probes succeeded. However, this was not sufficient: ccache subsequently failed to create temporary files inside existing shard directories (`Permission denied`), as recorded in each `logs/build.log`. Thus nested existing directory modes/permissions remain incompatible; no further fix or retry was attempted under the one-correction limit.

## Run conditions and evidence

- Image: `sha256:28c37cb05fcdcde295188ac7ac674bb98ee7c8048b4e9fd0e28045b8edd224ff`
- Source revision: `14cda36b68ca5df18f78837e2f0a771009bdbb53`
- Workers: A1, A2, B1, B2, dispatched together; observed peak overlap 4.
- Parent: 2432 MiB, CPU quota 2432%; children: 2048 MiB and 4 CPUs each; swap limit 0.
- All child cgroups were verified under the batch parent before workload probes/build.
- Two child OOMs are positively evidenced: B1 and B2 have Docker `OOMKilled=true` and child cgroup `memory.events oom_kill=1`. A1 and A2 have `OOMKilled=false` and `oom_kill=0`. OOM status is not inferred from exit codes.
- Build failures also include the independent cache permission error; therefore the OOMs do not make this a valid protocol/workload success.
- Seed SHA-256 before and after: `897680c502c11384b295ac9d7e721ceeb11c6ad7a15bae0191722231275d351e` (unchanged).
- All four containers absent, worker work/source/private-cache directories removed, and parent cgroup/systemd envelope cleanup verified. Existing unrelated `multivibe-desktop` container was not touched.
- Full raw per-worker result/metrics/logs, parent samples, dispatch manifest, stdout/stderr, and exit code are retained beside this report. The manifest records `protocol_valid=false`, `workload_success=false`, `max_concurrency=4`, and `parent_removed=true`.

## Audit files

- `20261129T223559-840fd344/manifest.json`
- `20261129T223559-840fd344/parent-samples.json`
- `20261129T223559-840fd344/fixed_concurrency-private_warm/{A1,A2,B1,B2}/result.json`
- Per-worker `logs/build.log`, phase logs, and metrics under the same worker directories
- `scripts/p43_workload_adapter_20261129.py` and `source-diff.txt`

No git push was performed. No host swap/cache controls were changed. No additional workload was launched.
