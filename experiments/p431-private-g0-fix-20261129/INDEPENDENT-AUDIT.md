# Independent audit — invalid G0 pilot

The only attempted batch was `20261129T223559-840fd344`, manifest unchanged. It is protocol-invalid for **two independently observed reasons**:

1. Parent CPU quota was not the required 4 CPU: manifest `resources.parent_cpu=2432`, `parent_cpu_max=2432000 100000`, systemd `CPUQuotaPerSecUSec=24.320000s`. This is 2432% = 24.32 CPU, not 400% = 4 CPU. All child CPU readbacks were 4 CPU. The pilot cannot be compared with the original protocol.
2. All four build logs show ccache `Permission denied` when creating files in existing cache shards. UID 65534 ownership adjustment and reported writable probes were insufficient; preserving them as a successful cache repair would be wrong. The user requested create/update/delete as worker UID; the delegated report describes create/delete, and the retained evidence does not independently prove all three operations across the failing shard paths.

B1 and B2 have positive child cgroup oom_kill delta and Docker `OOMKilled=true`; those are genuine adverse OOM observations, but neither repairs the independent protocol errors. Two additional workers also failed from cache permissions. Runner exit 1 and original manifest `protocol_valid=false` remain unchanged. Parent `memory.events`: `max=465`, `oom=19`, `oom_kill=2`; duration 8.29 seconds, actual worker-interval max concurrency 4. These are not valid G0 factorial measurements because parent CPU and cache treatment were incorrect.

Seed path/content hash before/after matched; all recorded containers absent, workspaces removed, parent inactive/removed on readback. No unrelated container changed. The one-correction-per-issue and isolation-anomaly stop conditions prohibit an automatic rerun. Do not change the original seed or widen project permissions to repair this.
