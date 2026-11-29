# Reproduction notes

Exact sources are from `experiments/p5-authorized-handoff-20261130/source/` at revision `165f00b`; use the hashes in P5_REPORT.md. Stage into `/workspace/projects/agent-resource-sandbox/.goal/p5-e2e-165f00b/` under the Desktop runner account. Existing Desktop input repository, pinned wheelhouse, Docker image, host model gateway credentials and sudo Docker access are prerequisites. Never expose credentials or host home to untrusted containers. A model-backed run consumes external model resources. Do not rerun without authorization; choose a new output path.

```
cd /workspace/projects/agent-resource-sandbox
runuser -u raeyu -- timeout --signal=TERM --kill-after=15s 650s \
  python3 .goal/p5-e2e-165f00b/e6_parallel_demo.py \
  --output experiments/p5-e2e-165f00b/demo --timeout 240
```

The exact invocation is also in `raw/command.txt`. `cgroup_probe.py` runs a bounded container using existing resource-policy functions and creates/removes its own unique transient slice. `lifecycle_probe.py` invokes the actual `role_container` with a harmless, scoped test executable for normal/timeout and a bounded 768-MiB cgroup OOM case; it creates disposable workspaces. Both require explicit authorization and must not be run against unrelated containers or cgroups. Original and corrected lifecycle probe outputs are retained under `raw/`. Read `P5_REPORT.md` before interpreting results: the common parent cgroup probe did not establish that the model demo uses that envelope.
