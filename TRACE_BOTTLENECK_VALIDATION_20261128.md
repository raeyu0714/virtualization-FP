# Trace-driven Agent Bottleneck Validation — Docker replay gate record

Date: 2026-11-28 (Asia/Shanghai)
Status: **INCOMPLETE; fidelity gate not established; oversubscription and policy matrix not run.**

## Authoritative source evidence

Official checkout: `tools/third_party/agentcgroup`, commit `65442d21fa5980fba76c45e67e5dcf559b8264be`.

The corrected roles are:

- HIGH: `experiments/all_images_haiku/dask__dask-11628/attempt_1/resources.json`
- LOW1 and LOW2: two copies of `experiments/all_images_haiku/sigmavirus24__github3.py-673/attempt_1/resources.json`

Source hashes: Dask `84f7c4f16f1aebe8841b41f721c71b0c045a700c86c02988e5cea5e3b7965757`; GitHub3 `2623d562e4d64a730acdc12f9a57b44194e299deeed318cd2c7705e858c967ea`. Dask has 95 samples over 98.338406 s; memory strings are parsed with binary units (GB=2^30, MB=2^20, kB=2^10, B=1). Its sampled used-memory maximum is 320.9 MiB.

## Replay method and interpretation

The unmodified official adapter `tools/third_party/agentcgroup/agentcg/memcg/multi_tenant_test/trace_replay.py` was invoked within the existing Docker policy runner. It received no cgroup argument and did not create or join a worker cgroup. The replay uses `samples[*].epoch` and the used part of `samples[*].mem_usage`, sleeps by source elapsed time divided by speed, allocates/touches bytearrays toward sampled memory, and frees them as sampled usage falls. This is an approximation of sampled working-set behavior—not original allocator events, tool calls, waits, or agent execution.

The successful r2 invocation used speed 10×, a 100 MiB baseline, the pinned image `rust:1.88-bookworm@sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0`, and container limits 512 MiB memory, 512 MiB memory+swap, 0.5 CPU, and 32 PIDs. The runner's intended 50 ms sampling was effectively about 0.28 s due to Docker inspect polling. The replay log reports 95 samples processed, completion in 9.90 s, peak 421 MB, OOM=0, exit code 0. `/tmp/replay.json` was inside a container tmpfs and was not preserved on the host; no replay JSON artifact is claimed.

## Ancestry and live resource evidence (r2)

`results.jsonl` contains 37 `trace_cgroup_samples` (not `live_cgroup_samples`); 36 rows have usable live values, and the final row is unavailable after container exit. The captured PID is 3474726. The sampled path is `/sys/fs/cgroup/arsb.slice/arsb-b97447f9f0b4.slice/docker-4dc2505405429cf6476a17f17de564b508acec7df90181680131add85500b467.scope`. This is nested under the recorded parent `ControlGroup=/arsb.slice/arsb-b97447f9f0b4.slice`; Docker inspect records `CgroupParent=arsb-b97447f9f0b4.slice`, `Memory=536870912`, `MemorySwap=536870912`, `NanoCpus=500000000`, and `PidsLimit=32`. Thus the recorded path and launch metadata support correct ancestry and configured limits. A contemporaneous `/proc/<pid>/cgroup` file was not separately retained, so the evidence is the runner's sampled cgroup path plus parent and inspect records, not an independent procfs artifact.

Samples include `container_pid`, cgroup path, `memory_current_bytes`, `memory_peak_bytes`, `memory_events`, and CPU/memory/IO PSI. Recorded memory OOM counters remained zero in the samples; the inspect state also says `OOMKilled=false`. This is not evidence about any unrun multi-role condition.

## Fidelity comparison and gate decision

The preserved `dask-alignment.csv` aligns each valid cgroup sample to the nearest source sample at `replay_elapsed × 10`, comparing `memory.current` against source used memory plus the 100 MiB replay baseline. No interpolation is used. The first 0.5 s is excluded from error summaries to avoid overstating startup/allocation transients. This alignment is approximate: replay start and sample timestamps are not synchronized to the first allocation, Docker polling is coarse, memory.current includes runtime/kernel overhead, and there is no retained replay JSON for a second independent check.

On the 34 comparable rows after startup exclusion: MAE 25.50 MiB; RMSE 29.70 MiB; median absolute relative error 9.07%; p90 13.94%; maximum 17.47%; 34/34 are within 25% relative error. The highest measured `memory.current` is 439.57 MiB (sampled `memory.peak` maximum 439.59 MiB), while the maximum sampled source-used-plus-100-MiB estimate is 414.4 MiB. The 25% bound is reported descriptively, **not accepted as a pass criterion**: it was not predeclared, and the peak discrepancy and timing/overhead uncertainty prevent a defensible retrospective pass. Therefore fidelity is **not established**. Ancestry evidence is positive, but the required joint gate (fidelity AND ancestry) is not met; per instruction, no three-role oversubscription and no policy pilots were started.

## Preserved artifacts and hashes

Directory: `experiments/trace-bottleneck-validation-20261128/docker-dask-high-r2/`

- `results.jsonl` — original runner record, exit 0; SHA-256 `b60963ab7909fb127fa61d1a662ff52e49443faab819bdbd093ed56f3febfd41`.
- `dask-alignment.csv` — 36 live rows with source mapping, PID/path, memory, events, PSI; SHA-256 `5afa68180373b79d96f95908ee78edf7271c584e50d03e79b86bb753d68ab3cb`.
- `dask-alignment.svg` — approximate source-plus-baseline vs cgroup plot.
- `provenance.json` — settings, counts, and hashes. Official replay SHA-256 `b91aced47f336b219710f1c35264cfe5898c39075c9353cc6620d5aef4ec8fae`.
- `parent_envelope.json` and `parent_cleanup.json` — parent limits and cleanup evidence.
- Extracted `r2-results.json` / `r2-trace-samples.json` are convenience copies; `results.jsonl` remains the preserved raw runner record.

r1 is preserved separately as the failed output-write attempt; it is not repeated. The successful r2 replay was not rerun. The earlier custom adapter at `scripts/trace_fidelity_pilot.py` was not used and is explicitly excluded from this evidence.

## Reproduction (historical command shape; do not rerun this successful replay)

The exact Docker invocation and mounts are recorded in r2 `results.jsonl` under `argv`; replay settings and source hashes are in `provenance.json`. The relevant command inside the existing runner was:

```text
python3 -I /replay/trace_replay.py /trace/resources.json --speed 10.0 --base-memory-mb 100.0 --name dask-high --output /tmp/replay.json
```

`/trace` and `/replay` were read-only binds to the official source directory and official adapter directory. `/tmp` was container tmpfs; the output did not persist. Do not treat this log as a reproduction instruction to rerun r2.

## Comparison outcome and N/A values

- Three-role oversubscription: **N/A — fidelity gate not established; not run**.
- Linux Default direct-all, fixed concurrency, memory admission pilots: **N/A — not run**.
- Matched three-role arrival sequence, competition, queue/admission outcomes, makespan, successful throughput, and cross-policy comparison: **N/A — not run**.
- OOM/PSI under multi-role pressure: **N/A — not run**. Single-worker r2 sampled PSI and memory events are retained above; no OOM event was observed in the available samples.
- Bottleneck or policy-benefit conclusion: **none**. No claim of benefit or lack of benefit is supported.

No downloads, private host mounts, BPF/P4/cache work, global kernel changes, unrelated container changes, or push were performed. Parent audit/publication remains external.


Independent readback: 37 recorded samples, 36 available, matched output CSV 36 rows. The alignment is descriptive and not a predeclared fidelity pass. No policy experiment was run.
