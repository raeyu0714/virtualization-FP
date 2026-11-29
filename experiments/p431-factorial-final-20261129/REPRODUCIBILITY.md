# Reproducibility

Baseline: `db232ff9b79907cf6d79b5fa4b0c5c9425b9e5f9`; frozen adapter and policy were not edited. Expected SHA-256:
- `p43_workload_adapter_20261129.py`: `26f91df5154a7b235cfce98975056691c242e0420c8ba04f310b043f9f9aba83`
- `docker_resource_policy.py`: `6d6f04b5ad283320acc6f5143516c8c3aca196077c92553674fea180ac8acd0d`
- `cgroup_metrics.py`: `d3e29fab6735d02f02c5157f71a8bfca499d124c5fc1782015a25ec2509e8647`

The exact image ID, source revision, patch paths, seed and flags are pinned in the adapter. The runner needs the original Desktop project at `/workspace/projects/agent-resource-sandbox`, its source and seed, working sudo Docker and cgroup v2/systemd. Running the following creates real CPU/memory pressure; do not execute without authorization and sufficient host headroom:

```
python3 -I experiments/p431-g123-db857f8-stage/scripts/p43_workload_adapter_20261129.py \
  --arm ARM --cache-mode CACHE --parent-cpu 400 --parent-mb 2432 \
  --child-mb 2048 --child-cpus 4 --concurrency 4 --deadline 280
```

Arms: G0 `fixed_concurrency private_warm`; G1 `memory_admission private_warm`; G2 `fixed_concurrency shared_readonly`; G3 `memory_admission shared_readonly`. Each batch is wrapped by GNU `timeout --signal=TERM --kill-after=5s 295s`; invocation and actual stdout/stderr are preserved in `remote/`. See `orchestrate.py` for the fixed rotating order, stopping rules, and independent per-batch readback. Its absolute cutoff belongs only to this experiment and must not be blindly reused. `python3 experiments/p431-factorial-final-20261129/analyze.py` regenerates tables from archived raw manifests/logs and prior pilot directories.

Estimates are descriptive across independent batches; empirical quantiles use linear interpolation at index `(n-1)*p`. Task end-to-end latency is `finished_unix - queued_at_unix`, including setup and cleanup, and batch P50/P95 are calculated over four workers before aggregation across batches. Cache preparation is the sum of worker preparation durations, not wall-clock critical path; storage is logical file bytes for private copies, not physically exclusive disk allocation. Shared cache adds zero private copy bytes, not zero total storage. Missing killed-worker cache statistics are N/A in `workers.csv`.
