# Exploratory multi-agent contention pilot

The prior single-agent Dask/GitHub3 fidelity failures are preserved and not rerun. This experiment treats official replay as an approximate real-trace-driven load.

Six pilots ran: budgets 1536 MiB (sufficient) and 768 MiB (overcommit relative to measured aggregate peak ~1167 MiB), each under Linux Default, fixed concurrency and an admission-like reservation policy. Each runs Dask ×1 plus GitHub3 ×2 under a common project systemd parent, same CPU 200%, TasksMax 96, Docker image, isolation and arrival.

Results from `summary.csv`: sufficient all policies overlap 3 workers, complete 3/3, no OOM, ~10.85–10.93s makespan. At 768 MiB, Linux Default/fixed overlap 3, complete 3/3, produce parent max-event deltas 2406/2434 and nonzero PSI, with no OOM; makespan ~10.93–10.97s. The admission-like policy serializes (overlap 1), completes 3/3 with no pressure events but makespan 31.34s.

The 768-MiB results demonstrate actual common-parent memory pressure and a throughput/pressure tradeoff for this exploratory runner. They do **not** validate the existing P2 admission algorithm, because the new runner's local reservation rule was not independently shown to call that implementation. No causal or general performance claim is made.

See `EXPLORATORY_CONTENTION_AUDIT.md` and per-condition raw JSON, commands and parent/worker samples.
