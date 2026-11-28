# AgentCgroup analysis and baseline: progress snapshot

This is an interim snapshot, not a completed research goal. Source working directory: `/workspace/projects/agent-resource-sandbox` on the Linux desktop. Collection began 2026-11-28 and this snapshot was prepared 2026-11-29 (desktop time). The working directory itself is not a Git checkout. This Git checkout was prepared separately for delivery. A coding session remained active at snapshot time; later changes are not included automatically.

## Data analysis

See `agentcgroup-local-analysis-corrected-r1-20261128/REPORT.md`, `summary.json`, `inventory.json`, `stats.csv`, `candidates.csv`, `distributions.json`, and `representatives.json`. The corrected inventory reports 227 valid resource files, 70,245 samples, 56 terminal-zero traces and 227 distinct hashes. The four nonidentical representatives are stable, bursty, high-memory (`Medical_Bio_Hard`) and mixed (`sqlglot-4014`). The selector uses raw change rate for the stable tie-break; analysis MB/GB are decimal, whereas the replay uses powers of 1024. The earlier corrected and initial analyses are preserved without overwriting them.

## Prior native and Docker replay

The original multiworker results, condition files, telemetry and failed attempts are in `agentcgroup-local-analysis-20261128/`. Paper-inspired Dask plus two GitHub3 workers at 1100 MiB produced two parent OOM kills in both native and Docker runs; at 1300 MiB all three completed in each single run. These are exploratory observations, not a fair native-versus-Docker performance comparison: CPU quotas differed and startup was not synchronized. Swap zero and 100 MiB synthetic base are harness settings; the paper's exact swap setting is not established. A native systemd run incorrectly sampled cgroup root after worker termination; retain but exclude the affected worker samples.

The mixed and high-memory exploration includes both failures and successes: the true high-memory representative with stable and bursty completed 3/3 under each of 8192 and 10240 MiB Docker parent limits, one run each. A historical `high_memory` raw label for sqlglot was erroneous; it is the mixed representative. See the corrected analysis for details and raw paths. Finite descendant containment probes are included. Early systemd probe transcriptions lack the original timestamped command outputs and are not complete raw evidence.

## P2 adapter and multitrace experiments

The existing P2 Docker `dispatch()` supplies the actual admission policy; it is not the AgentCgroup BPF controller. See `v13-P2-REPAIRED-ANALYSIS-20261128.md` and `v12-*` / `v13-*` artifacts. The 768 MiB parent fixed and memory-admission arms used two identical official replay traces and a 512 MiB worker cap: both workers completed in each arm, fixed overlapped, and admission serialized. The raw admission records show peak active 1 and 512 MiB reserved; an earlier report table claiming 2/1024 was corrected in this delivery copy. Live samples contain verified child limits. These are one-run observations, not statistical comparisons.

The 600 MiB fixed arm recorded parent `oom=3`, `oom_kill=2`, with both replay outputs missing. No corresponding 600 MiB admission arm is included; serialization would be the policy mechanism, not a reason to omit that controlled comparison. Earlier 256 MiB worker-cap failures, cgroup readback failures, an interrupted admission run, empty samples, and defective accounting records remain in their original directories and must not be presented as successful comparisons. PSI is diagnostic, not an admission trigger.

## Verification and open work

The desktop independent snapshot of `scripts/docker_resource_policy.py` SHA-256 `d1415d0bf5ae4def1a90c0b0c35f5ac1bf2bd832cbf3fbf0d40f0815e9c19007` passed 24 focused tests in the desktop Python environment. The local delivery host has no pytest installed; this is not a local test pass. Verify hashes if later code changes occur. Further work remains: a 600 MiB admission comparison, appropriate repetitions, reconcile timing/CPU and paper conditions, audit all raw outputs, and update the complete report. No kernel or host-wide swap change, P4 fusion, or new resource management architecture is claimed.
