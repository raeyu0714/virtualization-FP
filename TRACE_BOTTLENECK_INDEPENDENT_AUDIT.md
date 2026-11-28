# Independent audit — trace bottleneck validation

- The paper's §6 roles are Dask once plus GitHub3 twice; pre-commit/faker is a different experiment and is excluded.
- Source and replay hashes are recorded in `TRACE_BOTTLENECK_VALIDATION.md`.
- The only experiment status is `blocked`; the matrix flag is false.
- No pilot output contains replay JSON or cgroup samples; no performance metric is zero or successful.
- Captured failure evidence indicates cgroup path/name collision (`FileExistsError` / `mkdir ... File exists`), not a verified successful privilege setup.
- No Docker container or systemd trace unit remained after cleanup.
