# P3 performance comparison — audit correction

## Status: incomplete; no valid 5×3 comparison claim

An independent audit found that the earlier `p3-formal-20261128-193300/run_formal_comparison.sh` set `CCACHE_READONLY=true` in all arms. The recorded Private Cold rows did not produce cache entries: their logs show read misses and preprocessed-cache misses, but not `local_storage_write`. They are invalid as Private Cold and are excluded. The recorded Private Warm rows demonstrate hits after a preparation invocation, but that measured invocation was also forced into read-only mode; they are not a normal writable private-cache comparison. Although read-only cache hits can be a legitimate deployment mode, comparing them with a normal writable warm cache answers a different question. The old warm rows are preserved as read-only-mode observations, not claimed as the requested treatment.

The five prior Shared Hit rows remain valid for their stated treatment: actual direct hits from the seeded read-only shared cache, distinct workspaces with alternating UIDs, successful compile/link/run, and matching output hashes. The two-UID pilot also passed its compile/link/run and cache-tree immutability checks; it was not repeated.

Only the invalid Private Cold group was targeted for correction. Two bounded correction attempts were made in distinct directories and preserved:

- `p3-private-cold-correction-*`: used the wrong ccache source path and failed before compiling.
- `p3-private-cold-correction-pathfix-*`: ccache was mounted at the wrong relative location and failed before compiling.
- `p3-private-cold-writable-*`: used a writable private cache and left `CCACHE_READONLY` unset, but the workspace invocation failed because the container could not see `main.c` at its working directory. No row passed the cache-miss + cache-write + compile/link/run gates.

No successful prior group, pilot, or shared-cache row was rerun. The raw attempts and logs remain intact. No accepted corrected Private Cold repetitions exist; the requested comparison is therefore incomplete.

## CPU accounting and preparation cost

Earlier accepted rows recorded no container workload CPU time. The image does expose `/sys/fs/cgroup/cpu.stat` (cgroup v2, `/proc/self/cgroup` is `0::/`), so CPU accounting is technically available, but adding it now would require rerunning successful groups. That was prohibited; CPU time for the retained successful shared-hit rows is reported unavailable, and no host Docker-client CPU is substituted. The failed cold attempts contain cgroup samples but failed before compilation, so those deltas are not valid workload measurements.

Shared-cache preparation cost is unavailable. Existing historical producer evidence does not establish matching preparation scope and seed provenance for this exact small-C pilot/cache, so it is not reused or inferred.

## Artifacts and reproduction state

- Earlier run and all original rows: `p3-formal-20261128-193300/` (preserved; invalid cold and read-only warm rows excluded as above).
- Corrected cold attempts and raw logs: sibling `p3-private-cold-correction-*`, `p3-private-cold-correction-pathfix-*`, and `p3-private-cold-writable-*` directories.
- Updated report: this file.

No downloads, rebuilds, global changes, cleanup outside new run directories, or push were performed. This report does not assert formal completion or a performance conclusion.

## Independent publication audit

The preserved original runner's `audit.txt` and CSV correctness labels indicate process-level success, not formal acceptance: private-cold used `CCACHE_READONLY=true` and is invalid as a writable private-cold measurement; private-warm was also read-only. CPU time was not captured for the successful prior shared-hit rows and the shared seed preparation cost is unavailable. These rows cannot satisfy the requested complete comparison. Raw records are retained without rewriting. The small C workload does not represent full-build performance.

The attempted correction log errors themselves are authoritative: first attempt logged `main.c: No such file or directory`, pathfix logged `/ccache: Permission denied`, and writable attempt logged `main.c: No such file or directory`. The earlier textual attribution of the first two causes may not precisely match those errors. No accepted corrected cold rows exist. The correction attempts and original runner are retained for reproduction and diagnosis; The attempted archive exclusions were not applied; this publication also includes generated cache and executable/object artifacts alongside raw logs, hash manifests and CSV records.
