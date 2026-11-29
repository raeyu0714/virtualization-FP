# P4.2.2 Python dependency pilot

Two single pilots ran the same three TraceLab test files (revision `5c6550b0d08beff983e9159fe2575e7a2334c8c1`) using `python:3.12.8-slim`, local image ID `sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0`, pytest 8.3.5 and existing `.venv/lib/python3.12/site-packages`. Both use `PYTHONPATH=/deps`, readonly source and dependency bind mounts, no network, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`, pytest cache disabled, and the same 4 CPU / 4 GiB RAM / zero swap / 512 PID cgroup settings. Live cgroup limit reads are preserved. Full commands, stdout, stderr, cgroup samples and results are included.

| Measure | Private copied dependency | Shared readonly dependency |
|---|---:|---:|
| Dependency preparation | 0.617821 s | 0.000050 s |
| Pytest wall (docker exec start through exit) | 0.401051 s | 0.401158 s |
| End-to-end (arm start through result, excluding cleanup) | 1.444734 s | 0.621603 s |
| Pytest cgroup CPU delta | 0.347118 s | 0.342345 s |
| Container cumulative cgroup memory.peak | 26,001,408 B | 25,669,632 B |
| Sampled memory.current peak | 24,510,464 B | 24,150,016 B |
| Incremental `du` allocation estimate | 448,225,280 B | 0 B |
| Pytest | 42 passed | 42 passed |

The preparation timer covers the private `copytree` (or shared path selection); the end-to-end timer additionally includes `du`, container startup, readonly probe and pytest, but excludes final cleanup and the shared seed integrity hash. CPU is the test-phase cgroup counter delta, not copy CPU. `memory.peak` is container-cumulative, not an independently reset test-only peak. The 448,225,280 B is `du` allocated blocks attributed to the copy, not a verified filesystem-exclusive physical-space delta; reflink/deduplication can change actual incremental disk use. The existing image layers and base dependency storage are excluded from incremental benefit. A private dependency copy is the chosen treatment, not an inevitable cost for every Python agent.

Both readonly write probes passed; the original shared tree SHA-256 before and after was `d98ae801ed18991a69fa8277d156d6418689a3593b38a8d3689cd274149819f0`. The checksums cover relative paths and contents/symlink targets, not permissions or ownership. Both named containers were verified absent; the private copy was removed. Docker-managed child cgroups disappear with their containers; no separate parent slice was created. There were no bind-mounted writable work directories and no root-owned project files to remove in these runs; this runner cleans only its uniquely named containers and its own private dependency copy and does not recursively change project permissions.

A single very short test in each condition shows virtually identical measured pytest times; the observed end-to-end difference largely reflects copying and orchestration in this experiment. The runs were sequential, not randomized, and host filesystem caching is uncontrolled. No statistical significance or general resource benefit is claimed. No C++ runs, package installations, image builds or P4.3 work occurred. The validated test scope was executed directly as the two requested pilots; it was not separately run as an unmeasured preflight, so these results establish its success under the chosen environment only after the fact.
