# Readonly cache worker validation — 2026-11-29

## Result

One fresh, independent worker completed successfully using the existing seed cache, retained image and pinned ccache revision. The readonly mount probe failed to write as expected; the worker performed all 129 build steps and CTest passed 53/53 tests (some platform-inapplicable tests were explicitly skipped). The cache file manifests were byte-for-byte identical before and after.

The compiler-cache statistics log proves **116/116 cacheable calls hit (100%)**: 0 direct hits, 116 preprocessed hits, 0 misses. No uncacheable result counters were recorded in the 464-line stats log. This measurement comes from the final `ccache --show-log-stats` section; the normal `--show-stats` counters in the same log report the stats log's initial accumulated snapshot (0/116), so they are not the worker result.

## Inputs and execution

- Image ID: `sha256:28c37cb05fcdcde295188ac7ac674bb98ee7c8048b4e9fd0e28045b8edd224ff`
- Source revision: `14cda36b68ca5df18f78837e2f0a771009bdbb53`
- Seed cache: `experiments/p4-shared-cache-minimal-20261129/attempt-20261129T022202/seed-cache`
- Native Docker settings: `--cpus=4 --memory=4g --memory-swap=0 --network=none`; source/cache readonly, separate fresh writable `/work`, no home or secret mounts.
- Worker wall time: 42.377 seconds; worker started 2026-11-29 02:42:17 CST. Compilation/configuration completed at 02:42:22 CST (5 seconds; Ninja compiled 129 steps, all cache hits). CTest took 37.19 seconds.
- Return code: 0.
- MemAvailable remained above 8 GiB throughout the invocation; final observed value was about 23.2 GiB.
- The named `--rm` container is gone. Docker was run with the requested limit flags; post-run `docker inspect` cannot recover the removed container's effective limits or cgroup CPU/memory peak values. Host cgroup aggregates are not per-container, so no per-worker CPU usage or peak-memory figure is claimed.

## Artifacts

All data is under `experiments/p4-worker-stats-20261129/worker-20261129T024217/`:

- `worker.log` — complete stdout/stderr and CTest output
- `work/ccache-stats.log` — raw compiler-result counters
- `cache-before.sha256`, `cache-after.sha256`, `cache-hash-diff.txt` — 405-entry manifests, empty diff
- `command.txt`, `image-id.txt`, `source-revision.txt`, `source-status.txt`, `source-tree-sha256.txt`
- `start-wall.txt`, `finish-wall.txt`, `result.json`, `exit-code.txt`, `parsed-results.json`
- Fresh build tree retained locally under `work/build` for audit; it is not part of a GitHub artifact or push.

No image rebuild, seed run, extra experiment, push, or broad cleanup occurred.
