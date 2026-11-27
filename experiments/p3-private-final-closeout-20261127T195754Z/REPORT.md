# P3 performance comparison — final private closeout

## Status: corrected private closeout complete; comparison remains partial

The original `p3-formal-20261128-193300/run_formal_comparison.sh` set `CCACHE_READONLY=true` for all arms. Its Private Cold rows lacked `local_storage_write` and are excluded. Its Private Warm rows were read-only-mode cache hits, not normal writable private-cache observations. They remain preserved as a distinct read-only treatment and are not included in this private comparison.

The new private-only closeout is `./` (relocated under experiments; raw Desktop paths unchanged). It used the successful image, ccache binary, compiler/toolchain mounts, input/include paths, resource envelope, network-disabled mode, and workspace/cache mount layout. The only cache-policy change was the authorized one: private cache was mounted read/write and `CCACHE_READONLY` was unset. Container preflight checked `/ccache`, `/work/main.c`, writable `/cache`, image/version, and cgroup-v2 availability.

Five paired rounds passed. Each cold invocation logged `cache_miss` and two `local_storage_write` results, then linked and executed `p3-ok`. Output artifacts were removed between phases; each warm invocation logged `direct_cache_hit`, then linked and executed `p3-ok`. All object hashes are `3980cafb19fcc7afc97b616acd31db5d36948c7d0ddf5321c8fc8fc2b3963d66`; all executable hashes are `183e705ca2f10f375636914f404c3c8680f482e25a5a39ab73ad05444e0cd28b`. Every operation exited 0 and was below 60 seconds.

The workload is explicitly the existing small C program (`main.c` and `p3.h`), not the larger ccache build. This is a bounded mechanism/performance observation, not a general performance conclusion.

## CPU, storage, and comparison limitations

CPU is measured as before/after deltas from the container's cgroup-v2 `/sys/fs/cgroup/cpu.stat`; `/proc/self/cgroup` identifies the container cgroup. Usage, user, and system microseconds are recorded for every new private operation. These are container cgroup deltas, not Docker-client CPU. Cache bytes before and after each operation are recorded in `results.csv`.

The existing Shared Hit rows in [prior Shared Hit CSV](../p3-formal-followup-20261128/p3-formal-20261128-193300/results.csv) were not rerun. Their CPU time remains **N/A**; CPU is not compared between private and shared treatments. Their valid shared-hit wall-time/hit/correctness evidence remains a separate prior treatment. Shared-cache preparation cost remains **unavailable** because matching seed and preparation scope could not be authenticated.

No complete 5x3 comparison is claimed: this closeout supplies five corrected private cold/warm pairs, while the preserved Shared Hit rows lack CPU accounting.

## Earlier failed correction attempts

Raw attempts remain in sibling `p3-private-cold-correction-*`, `p3-private-cold-correction-pathfix-*`, and `p3-private-cold-writable-*` directories. They failed before valid compile/cache-write gates and are not counted. The successful final run is separate and did not overwrite prior records or Shared Hit evidence.

## Evidence

- `results.csv`, `results.sha256`, `manifest.txt`
- `logs/preflight.log`
- `logs/round-{1..5}-{cold,warm}.log`
- [prior follow-up](../p3-formal-followup-20261128/) for Shared Hit/pilot records and invalid private observations

The original run reports no repeated Shared Hit group, downloads, rebuilds, broad cleanup, or global changes. Its evidence was subsequently published to GitHub. The later organization commit does not alter raw records.


## Independent publication audit

The published raw CSV was independently parsed: 5 cold rows and 5 warm rows. Every paired round has cold `cache_miss` with at least one `local_storage_write`, warm `direct_cache_hit`, exit code 0, `p3-ok`, matching object/executable hashes, container-cgroup-v2 CPU deltas, and elapsed time <=60 seconds. Mean elapsed time is 0.174899346s cold and 0.156553936s warm; medians are 0.177113413s and 0.156221173s. The CSV SHA-256 was read back and matches `results.sha256`.

The preflight log file is empty in the captured artifact, so the report does not treat that file as independent preflight evidence; the actual container logs do show the requested ccache operations and successful link/run. Shared Hit rows were not rerun. This remains a small-C bounded private comparison plus prior shared-hit mechanism evidence, not a complete 5x3 CPU/performance comparison: shared CPU and matching shared-cache preparation cost remain unavailable.
