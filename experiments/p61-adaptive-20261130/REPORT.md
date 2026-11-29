# P6.1 resource-aware adaptive admission — five single pilots

Baseline `129bdc20ba2bc70e8e057ef0cd75d89a6950b344`. One new real C++ batch per R0–R4; no retries of OOM and no P0–P5 rerun. The unchanged P4.3 workload adapter, policy and cgroup helper hashes match baseline; `scripts/p61_runner.py` provides a separate P6 runner, and `scripts/adaptive_admission.py` is the proposed controller. All batches use identical parent 2432 MiB/4 CPU, child 2048 MiB/4 CPU, zero swap, shared read-only cache, source revision/patch/seed/flags and A1,A2,B1,B2 arrival order. Each batch verified child cgroups and seed integrity and cleaned named containers/workspaces/parent. Full raw manifests and phase logs are under `p61-adaptive-live-20261130/`; launch logs under `p61-adaptive-shell-20261130/`.

## Reservation profile and controller

Pre-run historical data came from the independently completed P4.3 serial G1 build, not the current pilot: A build-end cumulative cgroup peaks 443,654,144 and 443,039,744 bytes; B 1,235,050,496 and 1,232,470,016 bytes. Profile `reservation_profile.json` pins source-manifest SHA-256. Maximum per role ×1.30 rounded upward to 64 MiB yields A **576 MiB**, B **1536 MiB**. Unknown task uses 2048 MiB. Fixed 128 MiB parent headroom gives 2304 MiB admission capacity; actual Docker hard limit remains 2048 MiB. Predictions exclude current-run cache hits and peaks.

R4 uses FIFO head-of-line admission (no bypass starvation), reservation sum and parent monitor. Parent memory.current >=85% of budget, new OOM events or >=100 ms PSI-some delta pauses admission; <=70% current and <=20 ms PSI delta resume. Missing telemetry fails closed. `admission_decisions.jsonl` records every admit, wait and release with reasons; the parent series includes memory.current/peak/PSI/events. Unit tests `unit-tests.log` cover unknown full-cap, reservation budget/FIFO, pressure hysteresis and missing telemetry; 4 passed. These are controlled software tests, not proof of universal safety.

## Observed results

One batch each; worker interval concurrency includes setup and cleanup, not build-only execution. Parent peak is cumulative kernel cgroup memory.peak. See `comparison.csv` and `raw_results.csv` for full per-batch/per-worker values and N/A.

- R0 Fixed-1: **4/4**, 0 OOM, 194.74 s; peak concurrency 1.
- R1 Fixed-2: **4/4**, 0 OOM, 119.83 s; peak 2.
- R2 Fixed-4: **2/4**, 2 true OOM, 60.88 s; peak 4. Each B worker has child oom_kill delta 1 and Docker OOMKilled=true. Their cache stats are N/A.
- R3 full-cap admission: **4/4**, 0 OOM, 194.33 s; peak 1.
- R4 adaptive: **4/4**, 0 OOM, 156.54 s; peak 2, average worker-interval concurrency 1.305, successful throughput 0.02555/s. It is 38.20 s (19.62%) faster than R0 and 37.80 s (19.45%) faster than R3 in these single batches. R1 was faster than R4 in this run; no claim that adaptive beats fixed-2.

R4 actual worker cumulative build-end peaks were A1 434,429,952 B, A2 430,956,544 B, B1 1,218,778,088 B, B2 1,216,909,312 B, versus reservations A 576 MiB / B 1536 MiB. Both B reservations cannot coexist under 2304 MiB, explaining conservative serialization. R4 had 410 FIFO-budget waits and four admits; no R4 pressure-triggered pause or OOM occurred, so its high-pressure pause/resume behavior is only unit-tested, not demonstrated under real overload. Parent R4 peak 1,219,444,736 bytes; CPU 308.87 s; throttled 31.95 s; PSI-some total delta 9 microseconds.

## Limitations

Each group is a single sequential pilot; the apparent R4 improvement is an observation, not statistically established. Runtime pressure decisions use sampled cumulative PSI deltas and OOM events; long starvation is avoided by FIFO provided resource pressure eventually subsides, but indefinite sustained pressure intentionally pauses admission until deadline. The R4 profile derives from private-warm prior builds while pilots use shared-readonly; this mismatch limits estimator validity. The configured 1.30 factor/128 MiB margin are heuristics, not a guarantee against future OOM. Two initially slow rsync retrievals timed out; final tar retrieval preserved raw data and analysis recomputed from actual manifests, not fabricated results. The system does not claim to prevent all OOM or sandbox escapes.
