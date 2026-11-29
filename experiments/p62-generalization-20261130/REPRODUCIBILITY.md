# P6.2 reproduction

Baseline `2667e8e` and exact frozen hashes are in `orchestrate.py`; scripts and profile are archived in this directory. The `p61_runner.py` copy accepts `--workload W1|W2|W3` and strategy `R1` Fixed-2, `R3` Full-cap, `R4` Adaptive. Original Desktop paths, source revision, patch files, readonly seed, image and sudo Docker/systemd/cgroup v2 are required. This runs real bounded builds; only run with authorization and sufficient host headroom.

```
cd /workspace/projects/agent-resource-sandbox
runuser -u raeyu -- timeout --signal=TERM --kill-after=5s 295s \
  python3 experiments/p62-generalization-stage-20261130/scripts/p61_runner.py \
  --strategy R4 --workload W1
```

Controller orchestration used W1/W2/W3 × R1/R3/R4, one each, with a 280-second internal deadline. Its absolute deadline is specific to this historical authorization and must not be reused. Use `python3 experiments/p62-generalization-20261130/analyze.py` to recompute CSVs from copied manifests and logs. No current-run cache hit or memory peak is used as pre-admission input; reservations are loaded from the frozen historical profile.
