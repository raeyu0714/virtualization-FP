# Reproduction guide — P5 acceptance

Run from the Desktop source tree at `/workspace/projects/agent-resource-sandbox` on a Linux host with Docker, the pinned image available locally, passwordless authorized `sudo -n docker`, the E4 wheelhouse, and the authenticated host Claude CLI. The model credential is read by the host broker only; do not mount home/settings or print the token. The four-role run requires network access from the host broker/CLI to the configured local model gateway; role containers use `--network=none` and communicate only through a per-run Unix socket broker. The generic probes below need no model credential.

## Actual four-role demo

```sh
python3 /workspace/projects/agent-resource-sandbox/.goal/e6-independent-v1/e6_parallel_demo.py \
  --output /workspace/projects/agent-resource-sandbox/experiments/p5-security-acceptance-20261130/four-role-run \
  --timeout 240
```

The run creates a new directory exclusively, requires the real CLI, uses four role UIDs and workspaces, bounded container settings, read-only wheelhouse, broker-mediated artifact exchange, and an isolated final test. Evidence: `four-role-run/events.jsonl`, `four-role-run/{planner,core_implementer,test_writer,integrator}.stream.jsonl`, `four-role-run/summary.json`. Never rerun into the same output path.

## Bounded checks and evidence

Cross-worker denial used disposable tmpfs mounts created with distinct UIDs; first confirmed a write in the role's own mount, then confirmed the peer mount write failed with Permission denied. See `workspace-isolation-live.log`. The first bind-mounted probe was inconclusive and preserved separately.

Live seccomp state was read from `/proc/self/status`: `Seccomp: 2`, `Seccomp_filters: 1`, `NoNewPrivs: 1`, `CapEff: 0`; Docker inspect confirmed default profile behavior (no custom seccomp option). See `seccomp-live-probe.log`. Host cgroup ancestry and actual parent/child host process paths were read through `/proc/<pid>/cgroup` and `/sys/fs/cgroup/<path>`, not inferred from the container namespace's `/`. See `cgroup-host-ancestry2-details.log`.

A named bounded Docker OOM probe was inspected before cleanup: exit 137, `OOMKilled=true`, memory cap 48 MiB, network none, then removed by exact name and verified absent. See `runner-oom.log`. This is Docker lifecycle evidence, not native Sandbox memory enforcement. The actual `src/agent_resource_sandbox.py` timeout test used a one-second timeout and a child `sleep 30`; recorded status `timeout`/124 and process-group termination, with no surviving child. See `native-timeout-runner.log` and `native-timeout-live-process-check.log`. The native runner has no per-child memory cgroup; the 1 GiB allocation test succeeded, so native OOM enforcement is not claimed.

Exact SHA-256 hashes of the scripts invoked are in `executed-script-sha256.txt`; compare against the requested commit in the separate delivery checkout. No Git baseline comparison is possible in this Desktop tree.

The first generic direct shell probe was written and run from `/tmp/p5checks.sh`; its resulting logs include emitted assertions/errors and exit codes. Hash comparison used `find "$WHEELHOUSE" -type f -print0 | sort -z | xargs -0 sha256sum` before/after. Broker validation used actual `e6_broker_run.handoff()` and `_copy_validated()` with temporary directories underneath this experiment directory; no seed data was passed to the broker. See `broker-probe.log`.

## Cleanup verification

The four-role tool removes its named role containers. Verify independently:

```sh
sudo -n docker ps -a --format '{{.Names}} {{.Status}}' | grep e6- || true
sudo -n systemctl list-units 'arsb-p4*' --no-pager --no-legend
```

Do not use broad prune/kill commands. Normal and OOM lifecycle probes were removed by `--rm` or explicit exact-name cleanup; OOM state was retained until inspected. The Docker timeout cases demonstrated wrapper/session interruption and manual cleanup rather than automatic runner cleanup; their container IDs and statuses are recorded separately. The actual native Sandbox runner timeout is the distinct process-group cleanup check above.

## Reproduction limits

This was an acceptance sampling, not an escape test, security certification, performance benchmark, or exhaustive adversarial audit. Do not interpret default seccomp selection, cgroup namespace path `/`, or test results as proving host isolation. The broker/model run depends on external host-side gateway availability and consumes authorized model credits. No credentials should be copied into an experiment directory. Do not change historical experiments or systemd slices.
