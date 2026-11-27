# P3 final closeout independent audit

- Raw rows: 10 (5 cold, 5 warm), paired by repeat.
- Cold: 5/5 `cache_miss`, with `local_storage_write`; warm: 5/5 `direct_cache_hit`.
- Correctness: 10/10 exit 0, `p3-ok`, matching object and executable SHA-256 per pair.
- Timing: mean cold 0.174899346s, warm 0.156553936s; all operations <=60s.
- CPU: 10/10 container cgroup-v2 deltas; no Docker-client CPU used.
- Cache bytes: present before/after in every raw row.
- Shared Hit and its prior pilot were not rerun. Shared CPU and matching preparation cost are unavailable.
- Scope: existing small C program only; no full-build claim.
- The captured `logs/preflight.log` is empty; it is not counted as independent preflight evidence.
- Results SHA-256: 2b4b73c5f7fd9abb245f6686618cce39f2d58c769443054b6ed1c360ae343517  /workspace/projects/agent-resource-sandbox/experiments/p3-shared-cache-20261128-r1/p3-private-final-closeout-20261127T195754Z/results.csv
