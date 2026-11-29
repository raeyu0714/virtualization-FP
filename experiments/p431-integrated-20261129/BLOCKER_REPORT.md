# P4.3.1 Integrated Four-Group Pilot — Blocked at Preflight Cutoff

- Desktop absolute start: 2026-11-29 20:57:11 CST.
- Preflight/code cutoff: 21:02:11 CST (strict; no groups after incomplete preflight).
- Workload stop / overall deadline: 21:19:11 / 21:22:11 CST.
- Return-by time for Hermes audit/push: 21:18:30 CST.
- Actual work began at 20:57:54 CST. At 21:02:11, required preflight was incomplete; **zero P4.3.1 groups were launched**.

## Independent P4.3.0 audit (unchanged)

Inspected `experiments/p430-admission-repair-20261129/20261129T204757-10aac2c2/manifest.json`, the worker result records, exact recorded Docker names, and live `sudo -n docker inspect` output. Both recorded A/B CTest runs completed successfully with `exit_code=0`; seed hash before/after matched (`897680c502c11384b295ac9d7e721ceeb11c6ad7a15bae0191722231275d351e`) and parent cleanup was recorded successful. The manifest was invalidated because the runner required uppercase `No such`; real Docker emitted lowercase `error: no such object: <name>`. Independently inspected both exact names: each returned that lowercase missing-object error; `docker ps -a` contained only the unrelated `multivibe-desktop` container. No P4.3.0 admission rerun was performed. Original manifest and experiment files were not modified.

## Changes and checks

- Added `container_absent_result` to `scripts/p43_workload_adapter_20261129.py`, requiring nonzero exit plus explicit case-insensitive Docker `no such object/container:` stderr; success, daemon, and permission errors fail closed.
- Added parser tests at `scripts/tests/test_p43_container_absence.py` for actual lowercase stderr, uppercase missing container, success, permission denial, and daemon unavailability.
- Parser tests + existing policy suite: **28 passed**.
- Combined existing adapter correctness tests + parser + policy: **34 passed, 1 failed**. Failure is `scripts/tests/test_p43_adapter_correctness.py::test_worker_timeout_kills_container`, which expects a timeout-kill path the live adapter does not implement (deadline was already expired before launching commands). No experiment group was started.
- Host `MemAvailable` was 25,248,752 kB, and Docker image/service checks were available. But full existing tests, scoped non-workload cgroup termination/cleanup probe, and complete integrated experiment preflight were not completed before cutoff. No resource parent or worker containers were created.

## Blocker / disposition

The explicit safety instruction says not to start any group if preflight is incomplete by 21:02:11. Therefore this attempt is **blocked; no experiment results or four-arm comparison exist**. The corrected parser and tests are retained. Do not infer model-based results as pilot acceptance. Preserve all artifacts; request a separately authorized new timing window before any workload launch. No global Docker/host swap or unrelated service was changed.
