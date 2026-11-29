# P4.3.1 high-pressure G2 calibration

One real G2 group ran: fixed concurrency 4, A1/A2/B1/B2, shared readonly seed, parent 2432 MiB and child caps 2048 MiB, parent/child CPU 4, zero swap. No artificial allocation, no second budget or rerun. Live parent and all four child limits and ancestry matched; all readonly probes passed. The G2 runner was copied from exact `3ad0a10` source after SHA-256 verification, and narrowly changed to retain cgroup and Docker OOM evidence before removal (`adapter.diff`). 18 mock tests passed; full logs, source, command, manifest, per-worker results and 271 parent snapshots are preserved.

## Results

- Parent kernel memory.peak **2,550,136,832 bytes** (the 2432 MiB cap); `memory.events` final `max=1027`, `oom=19`, `oom_kill=2`. Parent memory PSI `some.total` increased **6013 µs**, `full.total` **6010 µs** (cumulative values, not wall-time percentage). These events and PSI establish real parent-budget memory competition; OOM was not artificially required.
- Two of four workers completed build and CTest (**50% success**), A2 and B1; CTest 53 total, 21 skipped each. A1 and B2 builds failed. Docker state for both recorded `OOMKilled=true` and their child `memory.events.oom_kill` increased from 0 to 1; parent saw two kills. Note Docker container remained running with PID 1 after a child process was OOM-killed: this is a cgroup descendant OOM, not proof the entire container died.
- Per-build ccache stats A2 **114/116 hits (98.28%)**, B1 **92/116 (79.31%)**. A1 and B2 failed before stats stage; hit/miss denominators unavailable, not 0%.
- Batch duration **71.086 s**; parent CPU usage delta from first live sample to final snapshot **197.160241 CPU seconds**. Four worker launch-to-finish intervals overlap; manifest max concurrency 4. This overlap includes container startup and cleanup, not necessarily four simultaneous compiler phases.
- Runner exit 1 because workload success is false; manifest records `protocol_valid=true`, `workload_success=false`. Seed before/after SHA-256 matched `897680c502c11384b295ac9d7e721ceeb11c6ad7a15bae0191722231275d351e`. All worker containers and workspace records were removed, parent slice removed; independent Docker readback showed only unrelated `multivibe-desktop`.

This is one pressure-calibration observation, not a comparative treatment or proof of a universal 80% threshold. Failed-worker stats and CTest are missing by design; preserving missingness is necessary. Metrics reflect container and parent cgroups, not whole-host cache drops or artificial malloc.
