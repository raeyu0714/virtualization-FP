# P5 Security & Reproducibility Acceptance

> **Independent audit qualification:** This is an incomplete acceptance, not an all-pass result. `security_results.csv` and `compatibility_matrix.csv` were conservatively corrected after independent review; see `INDEPENDENT-AUDIT.md`. The delegated observations below are preserved as historical detail where they conflict with the audited status. Actual demo bind-mount cross-worker isolation, distinct parent/child cgroup envelopes, and automatic Sandbox OOM/Docker timeout cleanup remain NOT TESTED. Two P5 probe containers required manual cleanup. The requested baseline does not contain the executed demo scripts, so exact baseline equivalence is unverified. Four-role compatibility is FAIL because one role's tests failed.

Date: 2026-11-30 (Desktop, +0800). Requested baseline: `b2d8bb96cc244fc456b7115e24ad3549001ce0a4`. This Desktop source directory is not a Git checkout and no delivery checkout was accessible, so comparison to the commit is outstanding. SHA-256 hashes of the exact scripts executed are saved in `executed-script-sha256.txt` for Hermes comparison. No source/runtime repairs, P0-P4 changes, or host-wide configuration changes were made.

## Actual four-role demo and compatibility result

The real model-backed demo `.goal/e6-independent-v1/e6_parallel_demo.py` ran with planner, core implementer, test writer, and integrator using its existing broker and pinned local Docker image. All roles returned exit 0 and the final network-disabled isolated container test passed (12 tests). However, the test-writer role attempted to run the authored addpkg suite before that role had the package source; it failed with `ModuleNotFoundError` (the independent Requests suite passed). That is a **compatibility FAIL**, not offset by the later integrator final test. See `four-role-run/events.jsonl`, role streams, `four-role-run/summary.json`, and the detailed integrator review artifact under `four-role-run/private/`.

## Security results

Full records are in `security_results.csv` and `compatibility_matrix.csv`.

- **PASS:** direct worker UID own-workspace write and cross-worker denial using disposable UID-owned tmpfs directories (`workspace-isolation-live.log`). Parent traversal was avoided; the own-write control succeeded and peer write returned Permission denied.
- **PASS:** nonroot UID, zero effective capabilities, readonly root/cache behavior, no outbound network, and exact bounded CPU/memory/PID/swap controls. The cache seed pre/post hashes match.
- **PASS:** live host-side ancestry for the named container and its live parent/child processes: `/proc/<pid>/cgroup` gave `/system.slice/docker-<id>.scope`; host cgroup files reported cpu.max `25000 100000`, memory.max `67108864`, pids.max `8`, memory.swap.max `0` (`cgroup-host-ancestry2-details.log`). The container’s own cgroup namespace displays `/`; host namespace evidence is authoritative for path.
- **PASS, default profile observed:** live `Seccomp: 2`, `Seccomp_filters: 1`, `NoNewPrivs: 1` in a Docker process (`seccomp-live-probe.log`). Docker inspect shows no explicit custom seccomp profile; the default profile is implicitly applied. Exact policy contents and syscall-by-syscall behavior were not audited.
- **PASS:** existing broker helper authorized handoff and traversal/symlink rejection. The symlink rejection is safe, but one path gives generic `FileExistsError`; no source changes made.
- **PASS for Docker OOM lifecycle:** named bounded OOM container reported exit 137 and `OOMKilled=true` before explicit cleanup; `docker rm` followed by inspect confirmed no remaining object (`runner-oom.log`). This is **not** native Sandbox-runner memory enforcement: `src/agent_resource_sandbox.py` does not impose a child memory cgroup. An OOM-adjacent native runner probe allocated 1 GiB and succeeded, recording ~1.06 GiB peak RSS (`native-oom-runner.log`).
- **PASS for native Sandbox timeout cleanup:** actual `src/agent_resource_sandbox.py` returned status `timeout`, exit 124 after one second and killed the process group; no `sleep 30` descendant remained (`native-timeout-runner.log`, `native-timeout-live-process-check.log`). Docker timeout experiments separately showed wrapper interruption does not ensure automatic container cleanup; named/anonymous probes were cleaned only by exact scoped ID/name. Do not claim Docker timeout auto-cleanup.
- **PASS as configuration evidence only:** actual model role containers had network=none, host broker credential not mounted/logged, and host home/settings not mounted. This is not proof against runtime/kernel compromise.

No result establishes that escape is impossible. No secrets were printed/copied. Acceptance traffic from the host model broker is distinct from isolated role-container networking.

## Cleanup and limitations

The four-role demo's labeled containers were independently absent after completion; all `p5-*` named probe containers were scoped for cleanup, and existing `arsb-p4*` slices remained active. Some failed attempts and their raw output are deliberately preserved; corrected successful probes are separate files. No historical P0-P4 artifacts were altered. The first direct bind-mount workspace probe was inconclusive due nested host directory permissions; the successful replacement is the independent tmpfs test above. See `cgroup-probe-cleanup.log`, `container-cleanup.log`, and `p4-slices-after.log`.

## Deliverables

- `security_results.csv`, `compatibility_matrix.csv`
- `P5_REPORT.md`, `REPRODUCIBILITY.md`, `README-p5.patch`
- `four-role-run/`: real demo evidence and artifact hashes
- `executed-script-sha256.txt`: hashes for exact demo, broker, probe and Sandbox source scripts
- raw security probe logs, pre/post cache hashes, and cleanup evidence
