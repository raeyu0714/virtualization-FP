# P4.2: three new cache treatments

## Conditions and validity

One new round each was run in order Shared Readonly, Private Warm, Private Cold. The same source revision, local Docker image ID, CMake flags, `/work/build`, 4 CPU, 4 GiB memory and zero swap were specified. Live child cgroup limits were verified for each. Full per-round build, CTest, ccache stats logs, phase cgroup deltas, and runner manifest are in the sibling round directories. Each build/test exited 0, CTest had 53 registered tests, 0 failures and 21 skipped. Each round including preparation and queue finished under 120 seconds. The shared readonly negative-write probe passed and cache hashes matched before/after. Private warm uses an independent writable seed copy; cache writes there do not alter the shared seed.

All three actual CMake-generated compile databases have identical SHA-256 `58c158b490ded5b0af7ed4af651ed02469e884140832998e1932ea5a2e8130a1` and 121 command entries. These databases contain compiler commands; the build logs separately record Ninja execution. `CCACHE_STATSLOG` is read via `--show-log-stats`, not the seed cache's stale cumulative counters.

## Build-phase measurements (one observation each)

| Group | cache hits / calls | build wall s | CPU s | sampled memory.current max bytes | cgroup block read / write bytes |
|---|---:|---:|---:|---:|---:|
| Shared readonly | 116/116 | 5.044 | 13.812 | 108285952 | 0 / 9437184 |
| Private warm | 116/116 | 5.027 | 13.862 | 59052032 | 0 / 9912320 |
| Private cold | 0/116 | 39.762 | 150.933 | 1243262976 | 0 / 11522048 |

The maxima are sampled `memory.current` within the build phase, not exact independently reset kernel phase `memory.peak`. I/O is cgroup block-device accounting and can reflect page-cache and writeback behavior; zero read bytes is not proof of zero logical I/O.

## CTest-phase and preparation

- Shared: 36.875 s wall, 38.204 CPU s, sampled current max 63,254,528 B, block I/O 0 read / 52,199,424 write B.
- Warm: 36.861 s wall, 38.215 CPU s, sampled current max 67,108,864 B, block I/O 0 read / 52,224,000 write B.
- Cold: 37.136 s wall, 38.547 CPU s, sampled current max 71,000,064 B, block I/O 0 read / 54,132,736 write B.
- Warm copy of existing seed: 3,303,889 bytes and 0.0288 s; shared reuses existing seed and records no new copy; cold starts empty. Original seed preparation happened earlier and is not included in per-round timing.

The warm and shared treatments greatly reduced observed build CPU and elapsed time versus this one cold run; test times were similar. A sampled lower build-memory maximum suggests potential to investigate lower admission reservations, but one sequential measurement per group is insufficient to establish a safe concurrent memory budget or statistical significance. No actual changed-admission experiment was run.

Raw `manifest.json` and individual `build-metrics.json`, `test-metrics.json`, `build.log`, `test.log`, `ccache-stats-summary.log`, `work/ccache-stats.log`, and `work/compile_commands.json` are preserved. Project build trees and private caches are excluded from the Git snapshot. No image or seed was rebuilt; no extra treatment was launched. Only scoped experiment containers were cleaned; an unrelated Docker service remained running.
