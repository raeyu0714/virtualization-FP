# P6.1 reproducibility

Source baseline `129bdc20ba2bc70e8e057ef0cd75d89a6950b344`. Run scripts under `scripts/` with the original Desktop project, pinned local image/source/seed/patches and sudo Docker/systemd/cgroup-v2 support. The prior profile manifest and its SHA-256 are specified in `reservation_profile.json`. The P4.3 workload adapter and policy scripts are unmodified copies; they retain absolute Desktop paths. CPU/memory pressure is real: run only on an authorized host with headroom and never against unrelated cgroups.

```
cd /workspace/projects/agent-resource-sandbox
runuser -u raeyu -- timeout --signal=TERM --kill-after=5s 295s \
  python3 experiments/p61-adaptive-stage-20261130/scripts/p61_runner.py --strategy R0
# Repeat only when separately authorized with R1, R2, R3, R4.
```

`R0` fixed 1; `R1` fixed 2; `R2` fixed 4; `R3` existing full-cap admission; `R4` adaptive. Runner deadline is 280 s including queue, with 295 s outer watchdog. Never rerun an OOM batch to improve results. Unit tests: `cd scripts && python3 -m unittest -v test_adaptive`. Analysis: `python3 experiments/p61-adaptive-20261130/analyze.py`. Exact raw files are under `p61-adaptive-live-20261130/` and `p61-adaptive-shell-20261130/`. Cumulative `memory.peak` is not reset per phase, and worker-interval concurrency includes setup/cleanup.
