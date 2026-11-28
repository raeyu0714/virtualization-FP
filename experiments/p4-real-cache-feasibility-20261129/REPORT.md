# P4 real-cache collaborative feasibility — 2026-11-29

## Status: 0/3 valid private rounds; 0/3 valid shared rounds

No arm batch was run. A deadline-bounded preflight established the pinned real project is buildable and its test suite passes on the host, but the locally present pinned Docker image has no CMake, Ninja, or CTest. The existing container runner uses host-toolchain mounts for a synthetic workload; adapting the full CMake/Ninja/CTest toolchain and its runtime dependencies into bounded child containers was not safely completed within this window.

## Real-project preflight

- Source: `tools/third_party/ccache`, clean checkout at `14cda36b68ca5df18f78837e2f0a771009bdbb53`.
- Configure: CMake + Ninja, Release, `ENABLE_TESTING=ON`, `ENABLE_BENCHMARKS=OFF`; exit 0.
- Build: 129 Ninja steps, `--parallel 4`; exit 0 within the 65-second preflight window.
- Tests: `ctest --test-dir /tmp/p4-ccache-preflight --output-on-failure`; exit 0, 100% passed, 0 failed of 53 (platform/dependency-specific skipped cases); total test time 35.41 seconds.
- Host MemAvailable remained approximately 24.5 GB at checks, above 8 GiB.
- Local image `rust:1.88-bookworm` is present as image ID `sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0`. Its repo digest spelling differs from the originally attempted reference. No pull occurred.
- Container probe showed gcc/g++ only among CMake/Ninja/GCC/G++/CTest, and its default user is root. It cannot run the real project build/test as-is.

## Runner status and containment

The existing `scripts/ccache_pinned_comparison.py` does not implement real-project build/test, strict queue-inclusive timeout, or fail-closed live controls. `scripts/p4_ccache_formal.py` runs real-project tests sequentially and locally. A draft adapter copied as `DRAFT-p4_real_cache_adapter.py` was written but not executed; inspection found unvalidated assumptions and incomplete failure cleanup, so it is not a validated runner and must not be used as experiment evidence. No experimental worker had its live ancestry/limits verified.

## Evidence, scope, and limitations

The exact preflight configure/build/test commands are in `experiments/p4-real-cache-feasibility-20261129/preflight-commands.txt`. Configure/build logs were not retained as standalone raw artifacts; their claimed exit codes and 129 build steps are session-reported and not independently verified. The preserved `host-ctest-LastTest.log` is raw CTest output; 53 total with zero failed (some skipped) and 35.41 seconds are session-reported and should not be interpreted as 53 executed passes. The build tree remains outside the artifact directory at `/tmp/p4-ccache-preflight`; it was not copied.

No concurrent cache arms, valid rounds, cache hit/miss denominators, cgroup CPU/peak memory, seed/copy cost, or admission opportunity are claimed. No cache-performance significance is inferred. No P0–P2 work, kernel/global swap changes, broad cleanup, unrelated services, home/secrets mounts, or push occurred. The checkout has no Git metadata; Hermes handles delivery.
