# P4 Integrated Evaluation (2026-11-28)

## Acceptance status: P4 incomplete — exploratory pilots only

These four pilot groups do not satisfy the requested P4 2×2 evaluation. They use wheelhouse sharing rather than compiler-cache reuse, lack verified ccache hits, and have mismatched parent CPU and task limits. They are not qualifying formal P4 repetitions. `median_elapsed_s` is the median of individual task elapsed times, not four-worker makespan. No factorial interaction or G3-vs-G0 causal conclusion is supported.

## Scope and execution

Four bounded five-repeat groups were run with the existing `scripts/docker_resource_policy.py` runner, pinned local Rust image, TraceLab checkout, offline wheelhouse, 40 MiB pressure touch, and project-owned parent slices. No P2/P3 mechanism or runner code was modified. Each group had a 120-second outer timeout and the runner's 45-second per-container timeout.

The first invalid pilot attempts for G1/G2 (`--repeats 1`) were retained by the task logs; the existing runner rejects fewer than five repeats. G1 was then corrected to `concurrency=2`, `budget=512` to create queued admission while preserving four 128 MiB reservations. G2 used the same common workload and envelope with shared read-only inputs.

## Results

See `analysis/p4_integrated_comparison.csv` for machine-readable values.

### G0 — docker_limits / private

- Raw: `experiments/p4-g0-docker-private-pilot-20261128`; 20/20 tasks, 20/20 inspect, 20/20 cleanup.
- Repeats: 5; median elapsed 3.992073 s; max measured task cgroup peak 89.707 MiB; median task CPU 0.976069 s.
- Parent: `ControlGroup=/arsb.slice/arsb-7affb2d94326.slice;CPUQuotaPerSecUSec=2s;MemoryMax=536870912;TasksMax=144;`; maximum observed active workers: 1; admission observation: serial dispatch by docker_limits.
- Logged dependency mode: `private_copy`; build/test: `PASS`.

### G1 — memory_admission / private

- Raw: `experiments/p4-g1-admission-private-pilot-r2-20261128`; 20/20 tasks, 20/20 inspect, 20/20 cleanup.
- Repeats: 5; median elapsed 3.892267 s; max measured task cgroup peak 89.699 MiB; median task CPU 0.902396 s.
- Parent: `ControlGroup=/arsb.slice/arsb-eb2ddb23369b.slice;CPUQuotaPerSecUSec=1s;MemoryMax=536870912;TasksMax=80;`; maximum observed active workers: 2; admission observation: observed overlap.
- Logged dependency mode: `private_copy`; build/test: `PASS`.

### G2 — docker_limits / shared

- Raw: `experiments/p4-g2-docker-shared-pilot-r1-20261128`; 20/20 tasks, 20/20 inspect, 20/20 cleanup.
- Repeats: 5; median elapsed 3.988567 s; max measured task cgroup peak 88.832 MiB; median task CPU 0.971071 s.
- Parent: `ControlGroup=/arsb.slice/arsb-777246c0b699.slice;CPUQuotaPerSecUSec=1s;MemoryMax=536870912;TasksMax=80;`; maximum observed active workers: 1; admission observation: serial dispatch by docker_limits.
- Logged dependency mode: `shared_readonly`; build/test: `PASS`.

### G3 — memory_admission / shared

- Raw: `experiments/p4-g3-admission-shared-pilot-r1-20261128`; 20/20 tasks, 20/20 inspect, 20/20 cleanup.
- Repeats: 5; median elapsed 3.950510 s; max measured task cgroup peak 88.723 MiB; median task CPU 0.943481 s.
- Parent: `ControlGroup=/arsb.slice/arsb-d2ad2fa17315.slice;CPUQuotaPerSecUSec=1s;MemoryMax=536870912;TasksMax=80;`; maximum observed active workers: 2; admission observation: observed overlap.
- Logged dependency mode: `shared_readonly`; build/test: `PASS`.

## Cache and factorial boundaries

The existing mixed runner's sharing mechanism is a read-only wheelhouse/shared dependency mount, not ccache. It logs `private_copy` or `shared_readonly`; it runs a real `gcc -O2` compile and latency binary, but it does not invoke ccache and emits no compiler cache hit/miss event. Therefore actual C/C++ cache hits are `N/A`, not inferred from reads, and no compiler-cache reuse claim is made.

All four groups completed the same four-worker mixed workload and five repeats, with common 512 MiB parent memory, 128 MiB per-container cap, 0.5 CPU, 32 PIDs, network disabled, read-only source/dependency mounts, and pinned image. G0/G2 use the existing runner's serial `docker_limits` dispatch; G1/G3 use memory admission at concurrency two and show maximum overlap two. This permits descriptive management × sharing observations, but not a clean four-cell factorial estimate for unconstrained four-way concurrency because management changes dispatch concurrency.

No OOM was reported in the captured task records; this is not an independently verified cgroup OOM-event count. No ccache hit rate or compiler-cache preparation cost is available. Parent cgroup properties and cleanup records are preserved in every raw directory. No global cache flush/prune, downloads, host credential mounts, or push was performed.

## Reproduction

```bash
timeout 120s sudo -n python3 -I scripts/docker_resource_policy.py --run --arm docker_limits --workload mixed_pressure --agents 4 --concurrency 4 --budget-mb 512 --repeats 5 --sharing private --output experiments/p4-g0-docker-private-pilot-20261128
timeout 120s sudo -n python3 -I scripts/docker_resource_policy.py --run --arm memory_admission --workload mixed_pressure --agents 4 --concurrency 2 --budget-mb 512 --repeats 5 --sharing private --output experiments/p4-g1-admission-private-pilot-r2-20261128
timeout 120s sudo -n python3 -I scripts/docker_resource_policy.py --run --arm docker_limits --workload mixed_pressure --agents 4 --concurrency 2 --budget-mb 512 --repeats 5 --sharing shared --output experiments/p4-g2-docker-shared-pilot-r1-20261128
timeout 120s sudo -n python3 -I scripts/docker_resource_policy.py --run --arm memory_admission --workload mixed_pressure --agents 4 --concurrency 2 --budget-mb 512 --repeats 5 --sharing shared --output experiments/p4-g3-admission-shared-pilot-r1-20261128
```


## Independent acceptance correction

The raw records were independently parsed: 80 rows total, 20 per group, with exit/inspect/cleanup and the recorded 38-test/GCC workload successful. However, `shared_readonly` is a read-only wheelhouse/dependency mount, not ccache; actual compiler cache hits remain N/A. G0/G2 serial dispatch and G1/G3 two-way admission also have different parent CPU quotas (G0 2s/sec; the other groups 1s/sec), so these records are descriptive and do not support a clean 2×2 causal interaction or unbiased G3-vs-G0 effect. See `P4_INDEPENDENT_AUDIT.md`.
