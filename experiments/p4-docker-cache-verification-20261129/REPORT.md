# P4 Docker cache verification — 2026-11-29

## Scope and result

This was a bounded, single-container seed attempt using the retained image only; the planned separate readonly-cache worker was not started. The seed compiled the complete 129-step project successfully, but CTest returned exit 8 because the image lacks `elfutils`/`eu-elfcmp`, which the project tests require. The worker was therefore correctly not started. No successful cache-consumer verification is claimed.

## Fixed inputs

- Image tag: `agent-resource-sandbox/p4-build-env:20261129`
- Image ID used and inspected: `sha256:70b433f7603daf6bbb2ff899a6af339ef6e8592398fb6f7299c73bddcf017476`
- Source: `tools/third_party/ccache`
- Source revision: `14cda36b68ca5df18f78837e2f0a771009bdbb53`
- Source tree archive SHA-256: recorded in `source-tree-sha256.txt`
- Host MemAvailable stayed above 8 GiB; the lowest sampled value was above 23 GiB.
- Both planned invocations specified `--network=none`, `--cpus=4`, `--memory=4g`, `--memory-swap=4g`, `--pull=never`, named containers, read-only source, no home or secret mounts, and direct stdout/stderr redirection to separate logs.

## Seed invocation

The first invocation failed immediately because its fresh workspace bind was not writable for the container UID; that raw log is preserved as `seed.log` only as the later successful-start attempt replaced it. The one authorized technical repair changed only workspace directory permissions and reran the seed with a fresh workspace. The repaired seed ran for 62.197 seconds and exited 8. It performed 129/129 Ninja compilation steps, then CTest ran 53 tests with failures such as `test.base`, `test.depend`, `test.direct`, `test.hardlink`, `test.masquerading`, `test.no_compression`, `test.pch`, and `test.split_dwarf`. The repeated failure reason was:

`Please install elfutils to get eu-elfcmp`

The seed log also records ccache counters, including cache misses and writes. Since CTest did not pass, this is not a valid seed for the requested verification.

## Worker

Not run, by design: the seed did not satisfy the required clean build-and-CTest gate. Therefore there is no readonly negative-write probe, before/after cache hash pair, worker hit/miss denominator, or worker build/test result. The image was not rebuilt or pulled. No containers remain.

## Artifacts

- `seed.log` — final seed raw output (direct file redirection)
- `source-revision.txt`, `source-status.txt`, `source-tree-sha256.txt`
- `image-id.txt`
- `seed-command.txt`, `worker-command.txt`
- `meminfo-samples.log`
- `cache-before-worker.sha256` is absent because the seed gate failed
- `worker.log` is absent because the worker was not run
- `scripts/run_p4_docker_cache_verification.sh` — bounded runner used; it remains for audit and was not pushed

The retained image and source were not modified. No push or global cleanup was performed.
