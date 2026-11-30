# P6.3.1 cold-cache calibration recovery

Baseline `b678f3bccca2bd220ab85898f955212f50220131`. One newly authorized single-worker calibration, one R4a reservation-only pilot, one R4b feedback pilot; no retries and no P0–P6.3 reruns. Original controller/profile/threshold hashes unchanged. Parent 2432 MiB/4 CPU, child 2048 MiB/4 CPU, zero swap and actual known Patch A remained fixed. Arrival schedule fixed before formal runs: two at t=0 and two at t=12 s; actual arrival log offsets around 0.30 and 12.36 s measured from runner start.

## Cold-cache correctness and calibration

A fresh experiment-owned cold seed contained one readable text marker `READONLY_MARKER.txt`, not a ccache entry. Before calibration, non-root UID 65534 read the marker and failed a write to the readonly mount (`control/readonly-preflight.log`). Cold seed hash `3ed033e2fa22349741cdf9750ca03be803b414c88e583b4e77172068383db057` and trusted seed hash `897680c502c11384b295ac9d7e721ceeb11c6ad7a15bae0191722231275d351e` matched before/after; trusted seed untouched. Every worker's actual cgroup-verified mount probe also passed. Seven controller/staged-arrival mechanical tests passed, exercising t=0/t=12 structure at scaled unit-test delay, FIFO, reservation budget, feedback ON/OFF and hysteresis; they do not substitute for real pressure evidence.

Calibration built and ran CTest successfully, 0 hits / **116 misses**. Worker build-end cumulative kernel memory.peak **1,240,363,008 bytes** (about 1182.90 MiB) versus warm-profile reservation **576 MiB**, an underprediction of about 606.90 MiB. Parent sampled memory.current peak 1,225,986,048 B and cumulative memory.peak 1,240,399,872 B. Build, stats, CTest and seed/cleanup evidence retained.

## Formal results

- **R4a feedback off:** 1/4 success, three OOM-affected workers, 105.00 s, interval max concurrency 4; parent OOM kill event delta **4**, parent peak 2,550,136,832 B. A1/A2/A3 each had positive child oom_kill evidence and Docker OOMKilled=true; A3's child recorded two kills. A4 completed with 0 hits/116 misses.
- **R4b feedback on:** 1/4 success, three OOM-affected workers, 106.00 s, max concurrency 4; parent OOM kill delta **3**, parent peak 2,550,136,832 B. A1/A2/A3 had positive child oom_kill plus Docker OOMKilled=true; A4 completed with 0 hits/116 misses.

Failure cache stats are N/A. `comparison.csv` and `raw_results.csv` contain per-worker outcomes, sampled/current and cumulative peaks, queue time, reservation-versus-observed peak differences. OOM-truncated peaks are lower bounds on resource demand and must not be interpreted as full successful-build requirements.

## Feedback analysis — no demonstrated pause/recovery

Both later workers became eligible at t≈12.36 s, while both initial workers were active and only 1152 MiB reserved. R4b admitted A3/A4 immediately with actual parent current **877,232,128 / 849,051,648 B**, below the 85% trigger (~2,167,616,307 B); reservation budget also had room. Subsequently parent reached memory.max and OOM occurred, but by then all four tasks were already admitted. **No pending task remained when high pressure occurred**, so no `wait` decision for pressure, no hold, no observed recovery/resume, and no evidence feedback prevented over-admission. This is a negative result under this fixed arrival sequence, not a proof that the pressure gate works or never works. Active work was not stopped by the feedback logic; observed build terminations were kernel OOM kills. `decisions-R4a.jsonl`, `decisions-R4b.jsonl` and complete parent time series retain timing/telemetry. Single batches do not establish statistical significance.

## Audit and limits

All worker cache probes, child hard limit/ancestry and cleanup checks passed; the seed stayed unchanged and independent final readback showed no experiment containers or active parent slice. 51 raw remote files matched local SHA-256. No profile, threshold or controller modified; the staged-arrival adapter is an experiment-specific copy of orchestration, not a change to those thresholds. `runner.diff` and `scripts/staged_arrivals.py` document wiring. The original calibration failure at `b678f3b` remains preserved. No malloc stress or synthetic real-run telemetry was used. Readonly marker method does not establish generalized cache behavior beyond this case.
