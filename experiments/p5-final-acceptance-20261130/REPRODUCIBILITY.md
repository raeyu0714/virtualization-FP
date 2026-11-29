# Reproduction and provenance

The exact staged source is under `source/`; see `source-sha256.txt` and the preceding P5's `executed-script-sha256.txt` for original-source provenance. The modified demo depends on the existing Desktop project, original Requests checkout and wheelhouse, `scripts/cgroup_metrics.py`, a local pinned Docker image, a host-only model broker, and an authorized Claude CLI. It uses Desktop paths intentionally; do not expose host home or credentials to containers. `e6_broker_run.py` derives project root relative to its execution location, so stage source under `/workspace/projects/agent-resource-sandbox/.goal/p5-final-source/`, owned and traversable by the runner user. Verify its content hashes before execution.

Actual command (this **failed**; execute only with explicit authorization and suitable isolated environment):

```
cd /workspace/projects/agent-resource-sandbox
runuser -u raeyu -- timeout --signal=TERM --kill-after=15s 600s \
  python3 .goal/p5-final-source/e6_parallel_demo.py \
  --output experiments/p5-final-run-20261130/demo --timeout 240
```

The demo output directory must not already exist. `python3 -I` failed to import the sibling broker in this staging layout; first and second startup failure logs are retained. See `run/demo/events.jsonl` and `run/demo/summary.json` for the real run. Container/role streams contain model-generated data and should be reviewed for secrets before publication. Source reproducibility alone is not proof of passing isolation or OOM/timeout cleanup.
