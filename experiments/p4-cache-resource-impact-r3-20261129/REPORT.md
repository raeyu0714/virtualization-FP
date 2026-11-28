# P4.2 interrupted retry — evidence and limitations

## Result: incomplete

The requested 3×3 comparison was not completed. The r3 manifest references two completed private-cold records from r2 and two completed private-warm records from r3; a third record in each group is incomplete. No shared-readonly rounds are recorded. A strict reuse audit initially failed (`fatal.txt`); therefore the two prior cold rounds are preserved as candidates, not unconditionally counted valid. Full cross-run correctness, cache-hit semantics, phase I/O, and reproducibility still need independent review.

The coding-session watchdog ended before its subprocess and Docker container, leaving private-warm round 3 running unsupervised. Hermes removed the exact named container `p4impact-priva-3-2d1fe4` and stopped only its parent `arsb-p4impact-7660f926.slice`; systemd readback showed `ActiveState=inactive`. That round did not complete and must not be counted. The earlier private-cold round 3 was likewise interrupted and excluded. Existing unrelated Docker service remained running.

## Observed records

- r2 private-cold 1 and 2: saved manifest records have `container_limit_verification.verified=true`, memory max 4 GiB, `memory.swap.max=0`, CPU `400000 100000`, pids 512; build and test return codes 0. Full CTest output is retained; 53 tests registered, including skipped tests, not 53 executed passes.
- r3 private-warm 1 and 2: manifest shows live child limit verification true and build/test rc 0. An earlier failed warm attempt is retained under a separate directory and `fatal.txt`.
- Phase records include cgroup snapshots/deltas and `memory_current_sampled_peak_bytes`. This is a **sampled current-memory maximum**, not an independently reset exact phase `memory.peak`. `work/ccache-stats.log` is retained where available. Cache/build trees themselves are excluded from this Git snapshot.
- Reported cache preparations for the two completed warm rounds are 3,303,889 bytes copied and approximately 0.028–0.029 seconds each. This is seed-copy cost, not original seed creation cost.

No meaningful three-arm comparison, statistical significance or admission-memory budget change can be established. Preserve `manifest.json`, individual phase logs/metrics, stats logs, and the failing attempt without rewriting historical evidence. `DRAFT-runner.py` is the final desktop snapshot and is unvalidated for resumed operation. Watchdog termination without child process-group cleanup is a known safety defect; correct and test scoped cleanup before any future launch.
