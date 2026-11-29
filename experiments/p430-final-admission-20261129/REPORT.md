# P4.3.0 final admission execution — workload completed, runner marked invalid

One Memory Admission group was run, no retry. Eight existing mocked tests passed (pytest exit 0, `pytest.stdout`); fixture was amended with a deadline/event and retained the original source-extraction-failure assertion. `adapter.diff` records the requested changes against e9642a3. The actual runner exited **1**, and its manifest `valid` is **false**. Do not overwrite that result or present it as a fully successful protocol validation.

## Observations

- A and B build and CTest phases each exited 0; CTest logs show the original 53-test suite with skips retained. Their phase ordering in the manifest is `build`, `stats`, `ctest`, with metrics and raw per-build stats copied to durable directories before CTest. File mtimes predate the final CTest log mtime but do not independently prove exact CTest start; the source and phase ordering establish the intended order.
- Per-build stats: A **114 hit / 2 miss / 116**, B **92 hit / 24 miss / 116**. Never use the cumulative seed `--show-stats` counts as per-build results.
- Recorded worker launch-to-finish intervals do not overlap: B began 0.150 seconds after A finished; B queue 42.808 seconds. Peak concurrency is 1 **for the recorded worker intervals**, not derived from sampled live cgroup series.
- Parent `cpu.max` read back `400000 100000`; parent snapshot memory.max 4 GiB and swap 0; both child snapshots confirm 4 CPU, 4 GiB, swap 0 and pids 512 with cgroup ancestry. The seed tree content/path hash before and after matched `897680c502c11384b295ac9d7e721ceeb11c6ad7a15bae0191722231275d351e`.
- Workspaces removed and parent cleanup read back inactive, no unit file or cgroup. Both unique container names were independently inspected after the run and each returned exit 1 (absent); Docker listed only unrelated `multivibe-desktop`.

## Why invalid

Runner records `container_absent=false` for both workers even though Docker `rm -f` returned 0 and post-run inspect returned `error: no such object: ...`. The check only accepts the case-sensitive string `No such`, so actual Docker wording makes absence unverified within the runner. Independent inspect confirmed each absent but does not retroactively change `manifest.json` or runner exit code. Given the requested one-group stop condition and no retry, no second experiment was run. The three-minute correction window and 240-second group limit were respected for this attempt.

The actual command and separate stdout/stderr/exit are in `runner/`; group manifest and logs in `run/`; source, test and diffs are preserved here. The parent create/remove failure cleanup changes and fixture additions were not tested by a live failure injection. No G0–G3 or fixed-concurrency pilot was run.
