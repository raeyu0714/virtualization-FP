# AgentCgroup local dataset analysis and bounded baseline status — 2026-11-28

## Scope and preservation

New analysis artifacts are in `experiments/agentcgroup-local-analysis-20261128/`; analyzer: `scripts/analyze_agentcgroup_dataset.py`. The official checkout was not changed (`tools/third_party/agentcgroup` commit `65442d21fa5980fba76c45e67e5dcf559b8264be`). Existing fidelity failure, prior exploratory contention evidence, P2/P3 material, P4 material and unrelated results were left untouched. No kernel/BPF controller/scheduler changes, host-wide swap changes, private mounts, or P4 runs were made.

## Dataset inventory and parsing

The recursive inventory covered **all 227** `resources.json` under `tools/third_party/agentcgroup/experiments/`:

| Category | Files |
|---|---:|
| `all_images_haiku` | 55 |
| `all_images_local` | 113 |
| `batch_swebench_18tasks` | 23 |
| `branchfs_motivation` | 18 |
| `replays` | 13 |
| `empirical_study_20260305_full` | 4 |
| standalone SWE-bench result directory | 1 |

All 227 are valid JSON objects with `samples` list and `summary` key; sample memory and time fields parsed. No malformed files and no byte-identical SHA-256 groups. The inventory retains each path, file hash/size, schema, category, stored summary, validity/error, row count, terminal-zero flag and duplicate paths. There are 56 terminal-zero final samples; they remain **included**, with no claim they represent teardown. Nothing is silently excluded. Schema-invalid records, if present in a future rerun, remain in inventory and are excluded from metric aggregates only because no sample series can be parsed.

`stats.csv` has one row per file. Per-run mean and peak use every parsed sample, including terminal zero. `peak_mean = peak / sample mean`. Duration is max timestamp minus min timestamp. Timestamps use numeric `epoch` when present, else ISO `timestamp`; points are sorted by time. Timestamp-normalized change rate is sum of absolute adjacent memory changes / elapsed time over strictly positive adjacent intervals. A burst is an adjacent absolute change strictly greater than 100 MiB; frequency denominator is full observed run duration in minutes. Accumulation proxy is trapezoidal sampled memory-level area in byte-seconds. It is a sampled occupancy-time proxy, **not** inferred allocation volume or number of allocations.

Distribution percentiles pool all samples (sample-count-weighted, not equal-weighted across runs); categories are separately summarized. `summary.json` checks totals. All four representatives are selected from a quality-filtered set of original workload traces: valid parsed series, at least 30 samples and 20 seconds observed, excluding `replays` and `branchfs_motivation` artifacts. Stable minimizes burst frequency then raw per-run `change_rate_bps`; bursty maximizes burst frequency then raw change rate; high-memory maximizes peak among traces with at least 30 samples and 20 seconds. The mixed representative must be distinct from these selections and is selected by a mixed score (peak × (1 + burst frequency / eligible-set maximum)) among remaining candidates. Ties resolve by source path. Change rate is not normalized across traces. Source strings with MB/GB suffix use decimal SI multipliers in this analysis, whereas the official replay parser uses 1024-based multipliers (about 4.86% difference for MB and 7.37% for GB values before rounding); original stats are preserved, and replay targets follow the official parser. All excluded traces remain in inventory and candidates; source IDs/hashes and statistics are retained. The initial unrestricted selection in the first report was superseded by a corrected representative set; the original 227-file inventory and per-run stats are preserved.

## Native replay method and baseline feasibility

Inspected official paper reference and repository method before considering replay. The AgentCgroup paper URL is `https://arxiv.org/abs/2602.09345`; local `paper-repo` submodule is empty, so exact paper-specific replay configuration is not locally available. Official reproduction docs identify characterization data and separate CPU/memory experiments. Official native replay is `agentcg/memcg/multi_tenant_test/trace_replay.py`: memory-level allocation/free following trace timestamps, page touch, 64 MiB allocation chunks, `--speed` (default 10), optional baseline, and optional cgroup membership. It parses but does not enact CPU samples. The official E2E runner sets `memory.max` but does not set `memory.swap.max`; swap equivalence cannot be claimed. The standalone native replay itself sets no resource limits. The containerized runner’s use of equal Docker memory and memory-swap is a distinct path and not a native replay match.

A bounded native pilot then succeeded for the stable source trace: 50× replay, 100 MB base, 768 MiB parent and 640 MiB worker limit, explicit swap=0 (paper does not specify swap). It completed in ~51.1 s with replay-reported 414 MB peak and no reported OOM. Native cgroup readbacks recorded zero swap, zero memory events and ~442.5 MB parent peak.

A second native pilot replayed the all_images_local GitHub3 burst trace at 50×, 100 MB base, 1536 MiB parent / 1300 MiB worker limits, swap=0; it completed successfully in 15.68 s. Parent peak was 1,145,839,616 bytes, memory.events all zero, swap remained zero, and PSI/pids snapshots were collected. Each is a single-worker pilot, not the requested load/overcommit matrix.

A bounded raw Docker pilot used the stable trace, replay speed/base, 768 MiB requested systemd parent budget and 640 MiB Docker worker budget. The process exited 0 in ~51.2 s and Docker inspect reported OOMKilled=false, but artifact extraction failed: the replay log says it wrote `/tmp/replay.json`, while `docker cp` reported the file absent. The first slice unit was named with a `.slice.slice` file, so readbacks showed infinity limits; this runner bug was corrected. A subsequent corrected Docker pilot still failed artifact extraction, although systemd readbacks confirmed MemoryMax=805306368, MemorySwapMax=0, CPUQuota=2s, TasksMax=96. Docker inspect confirmed worker limits (640 MiB, memory-swap equal to memory, network none, no capabilities). The corrected run exited 0 in ~51.2 s, OOMKilled=false; however no replay result JSON was recovered and the script currently does not sample the Docker parent cgroup events/PSI. Treat both Docker runs as incomplete, not baseline results. Both uniquely named containers and slices were removed; `docker inspect` returned no such object afterward.

Neither pilot establishes paper-exact swap conditions. Correction (2026-11-28): P2 is not N/A for lack of an implementation. `scripts/docker_resource_policy.py` contains executable `dispatch()` arms including `memory_admission`, `feedback`, `adaptive_feedback`, and hard-container-cap reservation semantics; historical formal parent-pressure and recovery runs are preserved. This does not make historical runs equivalent to official AgentCgroup trace replays, and historical recovery records with null controller metrics do not establish measured feedback behavior. No matching native-vs-Docker P2 trace comparison has yet been run. The paper's P2 comparison remains limited by its specified workload/controller scope and the paper's unspecified swap behavior; existing runs use explicit zero swap and must not be described as exact swap matches. P4 was not run.

## Results and artifact checks

The local dataset analysis is complete and reproducible. Per-run distributions across 227 files: duration median 236.78 s (range 2.08–2543.85); sample-mean memory median 210.46 MB (range 0.17–476.82 MB); peak median 288.1 MB (range 2.80 MB–4.06 GB); peak/mean median 1.375; burst-frequency median 0.457/min (range 0–56.11/min). These are descriptive source-data statistics, not new workload measurements.

Artifact SHA-256:

- `inventory.json`: `e0c62a23eaf5fbc6914d5a82c6d152082ce482278e25b89bdc56741afa5cbaa7`
- `stats.csv`: `99581f8cb18598eaf9049ade6aab26ff3a8ee4c6c23ddebdae86b269c2fee389`
- `distributions.json`: `827ad19a1347f92861bcae5e56b99a2246ac89cdbbf8008e1a3ab72ef2c3201d`
- `candidates.csv`: `5175b21e9a253fdff4ce765e46a4d572858651820c0a2f23d064e1255cfaea63`
- `representatives.json`: `ba7917d22aab0d8f40119bb79bd26c07d8dbedf17c0a6becc308011cdb01ba95`
- `summary.json`: `37e61730efb9b40dea7d57cf168df2379ac4e36131af70bc8b41fe28ec343e85`

## Reproduction

```bash
python3 -I scripts/analyze_agentcgroup_dataset.py \
  --data tools/third_party/agentcgroup/experiments \
  --output experiments/agentcgroup-local-analysis-20261128
```

Output must be empty unless `--overwrite` is explicitly passed to regenerate this analysis. Script uses only the standard library. The run reports 227 files, 227 valid, 0 invalid, 56 terminal-zero, and 227 unique hashes.

## Status update — concurrent validation completed

The corrected inventory, representative selection, mixed-composition runs, and current limitations are documented in `../agentcgroup-local-analysis-corrected-r1-20261128/REPORT.md`; the original inventory and historical stats remain preserved. **Important:** previous native-vs-Docker observations are not a fair resource/timing comparison: native CPU was uncapped, Docker used a 200% parent quota and 100% per worker, and neither mode synchronized worker starts. Do not infer comparative timing, throughput, PSI, or allocation latency. Conditions were run once each. Native CPU alignment was initially attempted by direct child creation under `/sys/fs/cgroup/arsb.slice` and aborted before worker launch because CPU is not delegated there; see the preserved attempt record. This is path-specific, not system-wide: a bounded transient-service control probe through the project systemd slice route accepted finite child CPU, memory, swap and PIDs properties with live systemd and cgroup-file readbacks, without launching a replay. The refreshed host observation was 23 GiB `MemAvailable` (30 GiB total) and 554 GiB disk, but `/arsb.slice` has no finite memory, swap, CPU, or task ceiling, and an unrelated `multivibe-desktop` container was running outside the experiment slice. The `Medical_Bio_Hard` trace (~4.06 GB peak) cannot be meaningfully exercised under the runner's existing 1300 MiB child cap; raising it without a verified parent ceiling and live reserve/abort checks would violate containment. No high-memory replay was launched. Earlier `/bin/sleep` probe readbacks are transcribed in `systemd-control-probe-evidence.md`, with missing raw transcript/timestamp disclosed. The Docker runner update has only syntax-checked; its full high-memory execution path remains unvalidated, and no replay was launched. An attempted safety-gate invocation exposed a runner issue before launch; only its uniquely named empty project slice was stopped, while the unrelated `multivibe-desktop` container was left untouched.

