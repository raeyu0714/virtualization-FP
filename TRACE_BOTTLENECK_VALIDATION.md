# Trace-driven Agent Bottleneck Validation — incomplete

## Status

**Blocked at the replay fidelity prerequisite; no pressure/policy matrix ran.** The project preserved the existing Sandbox, Memory Admission and Feedback architecture and did not load a new BPF controller or modify global kernel state.

## Correct source traces

Paper §6 (AgentCgroup, arXiv:2602.09345v3) specifies three concurrent sessions from two resource traces:

- HIGH: `dask/dask#11628`, source `experiments/all_images_haiku/dask__dask-11628/attempt_1/resources.json`, SHA-256 `84f7c4f16f1aebe8841b41f721c71b0c045a700c86c02988e5cea5e3b7965757`.
- LOW 1 and LOW 2: two replays of `sigmavirus24/github3.py#673`, source `experiments/all_images_haiku/sigmavirus24__github3.py-673/attempt_1/resources.json`, SHA-256 `2623d562e4d64a730acdc12f9a57b44194e299deeed318cd2c7705e858c967ea`.

The AgentCgroup checkout is pinned to `65442d21fa5980fba76c45e67e5dcf559b8264be`. The official memory replay is `agentcg/memcg/multi_tenant_test/trace_replay.py`, SHA-256 `b91aced47f336b219710f1c35264cfe5898c39075c9353cc6620d5aef4ec8fae`.

## Replay semantics and limitations

`resources.json` contains approximately one-second samples with epoch timestamps, human-readable `mem_usage`, `mem_percent`, and CPU percentage. The official replay parses sampled memory levels and allocates/touches/releases buffers at the requested speed. It approximates the observed memory curve; it does **not** recover the original allocator events, tool calls, waits, or application behavior. The two LOW roles intentionally use the same trace. The terminal `0B / 0B` sample in the GitHub3 source requires special handling and was not reinterpreted as an allocation event.

## Pilot result

No valid replay or cgroup time series was produced. The scoped pilot adapter created `experiments/trace-bottleneck-validation-20261128/`, then failed during project cgroup setup. Captured attempt state includes empty role directories and a blocked status record. The captured failure evidence includes project cgroup path/name collisions (`FileExistsError` / `mkdir: ... File exists`) for the generated cgroup suffixes; the prior status wording saying only “privilege/path failures” was too broad and is corrected here. Since no replay entered a valid cgroup, memory.current/peak, memory.events, PSI, OOM, makespan, throughput and admission events are all **N/A**, not zero.

The pressure matrix (low, near-saturation, oversubscribed × Linux Default, fixed concurrency, Memory Admission) was not started. No architecture benefit or non-benefit can be concluded from this run.

## Reproduction and retained evidence

```bash
cd /workspace/projects/agent-resource-sandbox
python3 -I scripts/trace_fidelity_pilot.py \
  --trace tools/third_party/agentcgroup/experiments/all_images_haiku/dask__dask-11628/attempt_1/resources.json \
  --role dask-high --out experiments/trace-bottleneck-validation-20261128/pilots/dask-high \
  --replay tools/third_party/agentcgroup/agentcg/memcg/multi_tenant_test/trace_replay.py \
  --speed 50 --base 100 --timeout 120
```

The adapter was project-scoped, used no private host mounts, and its cleanup left no Docker container or systemd unit. Its source remains at `scripts/trace_fidelity_pilot.py`; raw blocked status is retained at `experiments/trace-bottleneck-validation-20261128/status.json`. Empty attempt directories are retained as evidence of attempted pilots, not results.

## Conclusion

The architecture is **not evaluated** by this run. The missing condition for resumption is a corrected project-scoped cgroup adapter that allocates collision-free names and produces a valid replay/cgroup time series for all three paper roles. Until that gate passes, running policy comparisons would be unsupported.
