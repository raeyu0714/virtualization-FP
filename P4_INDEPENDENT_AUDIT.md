# P4 independent acceptance audit

## Status: incomplete; exploratory pilots, not qualifying P4 cells

`median_elapsed_s` is per-task elapsed median, not four-worker makespan.

## Verified raw coverage

The four published raw JSONL directories contain 20 rows each (four task identities × five repeats), 80 rows total. Every row has exit code 0, Docker inspect success, cleanup success, and the task stdout contains the recorded 38-test pass result and GCC compile/latency execution. The raw task metrics include CPU microseconds, memory current/peak and pids peak; parent envelope files record the actual parent slice properties. No OOM event is reported in the records; the published data does not establish a complete cgroup OOM-event count.

## Treatment boundary

The runner's `sharing=shared` treatment mounts a read-only shared wheelhouse/dependency directory; it does not invoke ccache and emits no compiler cache hit/miss event. The `sharing=private` treatment copies the wheelhouse. Therefore the published `actual_ccache_hits` value `N/A` is correct, and no compiler-cache reuse or P3 Shared Cache effect is claimed by P4. Successful GCC compilation is not a cache hit.

The management treatments are not a symmetric factorial intervention in these records: G0/G2 use the existing `docker_limits` serial dispatch (maximum active workers 1), while G1/G3 use memory admission with concurrency two (maximum active workers 2). The recorded parent CPU quota also differs: G0 records 2s/sec and G1/G2/G3 record 1s/sec. Consequently, the CSV supports descriptive bounded observations and separate management/sharing labels, not an unbiased 2×2 interaction estimate or a causal G3-vs-G0 effect.

## Missing or unavailable

Compiler cache hit rate and matching compiler-cache preparation cost are unavailable by design of the existing runner. The first invalid one-repeat pilot invocations were rejected by the runner and are retained in the agent task evidence; they are not formal rows. No P2/P3 mechanisms were modified and no additional scaling or Dashboard/P5 work was run.
