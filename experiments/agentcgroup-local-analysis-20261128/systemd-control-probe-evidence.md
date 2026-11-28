# Transient systemd limit control probe — evidence note

Date: 2026-11-28 (session date supplied by operator)
Purpose: validate project-scoped systemd parent/child resource-control route using `/bin/sleep`; no AgentCgroup replay was launched.

## Recorded readbacks

| scope | systemd property/readback | live cgroup file | observed value |
|---|---|---|---|
| parent | CPUQuota=200%, MemoryMax=256 MiB, MemorySwapMax=0, TasksMax=32 | `cpu.max` | `200000 100000` |
| parent | same | `memory.max` | `268435456` |
| parent | same | `memory.swap.max` | `0` |
| parent | same | `pids.max` | `32` |
| child | CPUQuota=100%, MemoryMax=128 MiB, MemorySwapMax=0, TasksMax=16 | `cpu.max` | `100000 100000` |
| child | same | `memory.max` | `134217728` |
| child | same | `memory.swap.max` | `0` |
| child | same | `pids.max` | `16` |

This is a durable transcription of the values recorded in the contemporaneous session notes; the original probe command transcript, unit name, timestamp, and raw output files were not saved, so this note does not claim to preserve them. It establishes that this transient systemd route accepted these settings at probe time only, not current limits or replay behavior.

## Current environment check (separate observation)

At the subsequent continuation check, `free -h` reported 30 GiB total and 23 GiB available memory, `df -h /workspace/projects/agent-resource-sandbox` reported 554 GiB available disk, and `arsb.slice` reported 353,431,552 bytes current with `memory.max=max`, swap max unlimited, `pids.max=max`, and `cpu.max=max 100000`. A separately running container named `multivibe-desktop` was visible. It was not inspected, stopped, or modified. The Docker socket was accessible only using `sudo -n`.

These observations do not establish that a multi-gigabyte worker is isolated from unrelated host/container memory consumption. In particular, the known project slice ancestry itself has no parent resource cap. No high-memory replay was launched based on the old per-worker 1300 MiB cap; a safe isolated parent/child setup and live host-abort instrumentation must be verified first.
