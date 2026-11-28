# P4 formal repair — incomplete

**Status: stopped at G0 pilot retry limit. No formal benchmark was run.** Prior `edac8d7` results remain exploratory pilots, not formal data.

G0 initial and retry each launched four Docker CLI workers, all exiting 125 before container creation. Exact recorded error: Docker `--mount` bind option included bare `rw`; Docker returned `invalid field 'rw' must be a key=value pair`. Both attempts failed with the same error; no ccache hit, compile, runtime workload, or live container cgroup was established. No repair beyond the permitted single retry was attempted. G1, G2 and G3 were not run by this runner after the all-pilot gate failed. No formal five-round P4 results or valid factorial effects are available.

The experimental runner `scripts/p4_ccache_formal.py` is an unvalidated draft and contains the failure; syntax parsing alone is not execution validation. `experiments/p4-formal-repair-20261128-retry1/pilot.jsonl`, `pilot-failure.json`, the worker logs and `manifest.json` retain exact results, commands/provenance and limits. The runner can be inspected for reproduction, but rerunning it without correcting the invalid option will reproduce failure. The user-requested limit prohibits further pilot runs in this attempt.

The attempt's manifest recorded equal before/after P3 seed tree listings; no shared hit was attempted. CPU, memory, OOM, hit rate, throughput, makespan and preparation-cost comparisons are N/A; G0/G1/G2/G3 formal rows: 0 each. Existing exploratory wheelhouse pilot raw was not modified.
