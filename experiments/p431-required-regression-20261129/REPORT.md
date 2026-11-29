# P4.3.1 required-regression recovery

`bb05a02` originally allowed `protocol_valid=true` with an empty parent snapshot and an exit-137 worker without any verified OOM evidence. Two direct tests reproduced both problems (2 failed, 3 passed, exit 1; `pytest.stdout`). The acceptance function now requires populated memory.current, memory.peak, CPU usage/throttling, memory.events OOM counters and memory PSI in all recorded samples; nonzero worker outcomes require explicit verified OOM evidence. A mock with explicit OOM evidence remains protocol-valid but workload-unsuccessful. Test assertions call the production function.

After repair, the full existing mock suite ran on Desktop: **20 passed in 0.52 seconds**, exit 0 (`pytest-2.stdout`), including the original 15. No Docker benchmark or new scheduler was run. The source is formal `scripts/`, not a snapshot.

**This is still not a fully validated four-group runner.** No runtime code currently derives `oom_verified` from authoritative parent/child OOM evidence, so actual OOMs fail closed until that integration is implemented. Tests for four actual Docker argv/cache mount scenarios, seed/copy/write enforcement and cleanup are still absent. Sampling failure handling and precise deadline/cancellation races remain unverified. A passing unit suite does not establish these missing user requirements; do not run the pilot on this version.
