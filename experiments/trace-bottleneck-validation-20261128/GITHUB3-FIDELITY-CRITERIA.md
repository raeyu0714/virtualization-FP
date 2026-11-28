# GitHub3 replay fidelity and pilot acceptance criteria — 2026-11-28

This criteria record is frozen before the GitHub3 Docker replay. It is not to be relaxed or changed after observing results.

## Fidelity gate

Use only the official AgentCgroup `trace_replay.py` through `scripts/docker_resource_policy.py`; no custom cgroup manager, scheduler, or replay implementation. Align each live `memory.current` sample to the closest source sample using the measured replay-start timestamp (retain both clocks/timestamps and document any startup/allocation timing uncertainty). The target is source `mem_usage.used` converted with binary units, plus the configured replay baseline and a separately documented runtime/kernel overhead baseline if one can be measured independently. Do not tune that overhead after seeing discrepancies. If it cannot be independently supported, report the baseline-only comparison and limitations.

A pass requires at least 30 valid aligned samples spanning at least 80% of the replay duration; median absolute error <=35 MiB; p90 absolute error <=80 MiB; and peak absolute error <=25% of the corresponding expected memory. Exclude terminal `0B` readings only when demonstrably post-completion/teardown and identify every excluded row and reason. Sampling is coarse/irregular; disclose cadence and do not present these values as allocator-level fidelity. Failure of any requirement stops the experiment before multi-worker tests.

## Experimental gate, only after fidelity passes

Run exactly one GitHub3 single-worker bounded pilot. A valid success is never rerun; preserve and report failures, fixing only a demonstrated harness/input error if necessary. If fidelity passes, run the original Dask source once and GitHub3 twice in three separate Docker workers, using the existing admission dispatch and Linux-default direct-all. Use a fixed, documented reasonable concurrency. Select sufficient and oversubscribed parent-memory budgets from empirically measured simultaneous source demand. Within each budget condition, keep budgets fixed across policies and match parent CPU/PID/swap limits, workload, arrivals, worker isolation, and Docker constraints.

Run one pilot for each of two budgets × three policies. Each batch has an explicit 120-second watchdog. Use project-scoped resources only and preserve raw source, runner outputs, event logs, samples, hashes, parent/cgroup settings, and reproducible commands. Confirm actual pressure using cgroup `memory.current`/`memory.peak`, `memory.events`, PSI, and observed worker overlap—not advertised oversubscription alone. Record actual OOM, successes, makespan, successful throughput, and admission evidence. Failed arms do not suppress independent safe arms. No benefit claim is warranted absent verified comparable outcomes; report negative results, uncertainty, and limitations.

No Dask repetition, P4/shared cache/dashboard/download/BPF/global changes/private mounts, push, or modification of preserved prior artifacts is authorized by this task.
