---
name: P2 matched-replay evidence
about: Repaired P2 control review and bounded multitrace outcomes
---

# P2 repaired matched replay analysis — 2026-11-28

## Scope and evidence

This report records the repaired executable P2 implementation in `scripts/docker_resource_policy.py`, its focused tests, bounded mechanical verification, and matched two-worker official replay arms. Historical v12/v13 failures remain preserved in their original directories and are not overwritten.

The implementation uses the actual `dispatch()` strategy. Fixed concurrency is an intentional overcommit baseline: it can reserve active declared caps above the parent budget. `memory_admission` reserves the complete declared per-worker cap and admits only when the active reservation fits the budget. PSI is recorded as diagnostic telemetry only and is not an admission trigger.

## Repair and tests

The trace monitor now validates parent availability and expected parent limits during execution, validates live child ancestry and child limits while Docker reports the container running, tolerates the bounded startup race while the child cgroup appears, and does not classify a normal post-exit missing cgroup as a safety breach. Safety aborts materialize pending tasks as aborted records before waiting for active workers, preventing additional launches and avoiding a pending-task spin.

Focused validation: `24 passed` in `tests/test_docker_resource_policy.py`; Python compilation passed. New regression coverage exercises post-exit cgroup disappearance and abort draining. A repaired bounded memory mechanical run produced 40 records, all exit code 0, peak active concurrency 2, peak declared reservation 288 MiB, fixed overcommit metadata, and no cleanup failures.

## Matched official replay, no pressure injection

Both arms used the same two official traces (Dask and GitHub3), arrival order, 512 MiB individual worker cap, 768 MiB parent budget, concurrency 2, pinned `rust:1.88-bookworm` image, official `trace_replay.py`, speed 50, 100 MiB base, per-worker CPU quota 100%, parent CPU quota 100%, PID limits, parent `MemorySwapMax=0`, and project-owned output/cgroup controls. Host MemAvailable was checked against the 8 GiB reserve. Both workers produced replay JSON and exited 0; samples retained worker/parent cgroup memory, swap, events, CPU/PID, PSI and host availability.

| arm | outputs | exits | queue seconds | elapsed seconds | observed peak active | observed peak reservation | parent sampled peak |
|---|---|---|---:|---:|---:|---:|---:|
| fixed_concurrency | dask, github3 | 0, 0 | 0.0013 / 0.0012 | 2.462 / 2.476 | 2 | 1024 MiB | 788,901,888 B |
| memory_admission | dask, github3 | 0, 0 | 0.0010 / 2.4135 | 2.412 / 2.423 | 1 | 512 MiB | 461,099,008 B |

Raw `results.jsonl` reports peak active 1 and peak reservation 512 MiB. The first worker ran alone, then the second was admitted after the first completed. Task timestamps show no overlap for admission, while fixed overlapped both workers. The worker sampled peaks were approximately 461,062,144 B (Dask) and 435,339,264 B (GitHub3) for admission, and 460,947,456 B and 435,384,320 B for fixed. Worker OOM-kill counters were zero. The replay-reported peaks were approximately 421 MiB and 406 MiB.

The pair is a valid bounded same-workload arm comparison, but it is one repetition and should not be treated as a statistical performance result. Fixed completed concurrently; admission deliberately serialized because 2 × 512 MiB exceeds the 768 MiB reservation budget. This is the intended semantic difference, not a PSI-triggered decision. Dispatch peak accounting confirms fixed reached active/reserved `2 / 1024 MiB`, while admission reached `1 / 512 MiB`. End-to-end makespan was 2.476 s fixed versus 4.835 s admission, and aggregate completion rates were 0.808 versus 0.414 tasks/s for these single runs only. Fixed parent sampled peak (788,901,888 B) slightly exceeded the nominal 768 MiB `memory.max` gauge value as recorded by cgroup sampling; no parent `oom`/`oom_kill` was observed, and the high/max event counters remained zero in the final sample. Treat the sampled peak as raw cgroup telemetry, not an uncapped-limit assertion.

## Pressure scenarios

A bounded fixed-concurrency pressure scenario used the same official traces, 512 MiB worker caps, speed 50, base 100 MiB, and 600 MiB parent budget. Both workers exited 137 before replay outputs. The parent reached 629,145,600 B and recorded `memory.events` `oom=3`, `oom_kill=2`; child ancestry and limits were verified in initial live samples. Host MemAvailable remained above the 8 GiB reserve. Raw cgroup samples and stderr are retained. This documents pressure inside the bounded parent envelope, not host-wide pressure.

The proven concurrent runner `stable-mixed` run at a 1300 MiB parent limit produced one success (`stable`) and two exit-137 failures (`bursty`, `mixed`), with its complete samples/results retained. This was not the same workload/composition or actual P2 scheduler, so it is auxiliary telemetry evidence only and is not combined as a matched arm.

A deadline-bounded batch on 2026-11-29 reused the fixed pressure candidate and added two fixed repetitions plus three admission runs; its exact filenames, validity criteria, OOM controls, queue/makespan/throughput and latency summaries are in `experiments/p2-high-pressure-600-20261129/SUMMARY.md`. The fixed arm count is exactly three valid OOM outcomes; the admission arm count is exactly three valid successful serialized outcomes. The admission runs intentionally do not reproduce fixed concurrent-overcommit pressure because full-cap admission at 600 MiB serializes two 512 MiB reservations.

## Limitations and safety

The matched pair has one repetition. No native-versus-Docker equivalence is claimed. The prior 256 MiB OOM failures, the v12 fixed post-termination verification failure, the v12 admission watchdog timeout after the first output, v13 timeout artifacts, and all earlier reports remain preserved. The full per-arm latency/PSI/event and makespan data are in raw results; failed workers have no replay output latency and are explicitly unavailable rather than inferred.

No kernel settings, BPF controller, host-wide swap, scheduler algorithm, P4, unrelated services/cgroups, private host-home mount, broad cleanup, or push was performed. The current checkout has no `.git` metadata; no authorized GitHub delivery working tree was identified. The report is prepared in this checkout for Hermes' verification/delivery.

## Artifacts

- `experiments/v13-multitrace-fixed-512-repaired/`
- `experiments/v13-multitrace-admission-512-repaired/`
- `experiments/v13-multitrace-fixed-512-pressure/`
- `experiments/v13-mechanical-fixed-repaired/`
- `experiments/v13-proven-runner-pressured/`
- `experiments/v12-multitrace-fixed-512/`
- `experiments/v12-multitrace-admission-512/`
- `scripts/docker_agentcgroup_concurrent.py`
- `experiments/agentcgroup-local-analysis-corrected-r1-20261128/REPORT.md`
