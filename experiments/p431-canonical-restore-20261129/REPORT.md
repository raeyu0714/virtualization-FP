# Canonical P4.3.1 adapter restoration

Baseline `f752cc974aa8d5666fa2e5606a30a75e9594f727`; restored exactly the three specified files from `experiments/p430-final-admission-20261129/` to `scripts/p43_workload_adapter_20261129.py`, `scripts/docker_resource_policy.py`, and `scripts/tests/test_p43_adapter_correctness.py`. Parser function and four tests came from `280befb`; the only adapter changes relative to baseline are the parser definition and its call replacing the case-sensitive check (`baseline-to-canonical.diff`). Policy and original test diffs are empty. Thus this restoration does not remove baseline prelaunch, cancellation, metrics persistence, workspace cleanup, seed hash, parent cleanup, admission_valid or exit handling; preservation does not imply those mechanisms are proven correct beyond the tests.

The exact matching Desktop copies ran:
`runuser -u raeyu -- /workspace/projects/agent-resource-sandbox/.venv/bin/python -m pytest -p no:cacheprovider -q scripts/tests/test_p43_adapter_correctness.py scripts/tests/test_p43_container_absence.py --tb=short`

Result **12 passed in 0.29s**, exit 0; raw stdout, stderr and exit are preserved. No Docker benchmark was run. Desktop and Git checkout SHA-256 were identical for all five source/test files. The original P4.3.0 manifest and previous experiment artifacts were not modified.
