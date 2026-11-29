# Parent sampler cancellation wiring — partial

The preceding version stopped the sampling thread on a cgroup read/write failure without notifying dispatch. The existing dispatcher now accepts an externally supplied `abort_event` while preserving its internal default, and the adapter's sampler sets that same event on exception. A mock regression confirms a pre-set event prevents any worker submission. The full existing suite on Desktop returned **21 passed in 0.54s**, exit 0; exact stdout/stderr/exit are retained. This is a minimal cancellation hookup, not a new scheduler. No Docker benchmark was run.

## Remaining blockers for the user's complete goal

Passing tests do not cover actual four-mode worker argv/mount/write behavior, or sampler exception/late join integration in a complete mocked batch. There is no production path deriving verified OOM from actual cgroup events, so real OOM cases fail closed. Parent telemetry validation does not guarantee consistent time spacing or independently validate kernel peak. Scope cleanup and resource parity across CLI, actual Docker commands and manifests need regression tests. The sampler still rewrites an ever-growing JSON file and does not atomically persist samples; failure is signaled, but independent durability has not been proved. Therefore this remains an incomplete runner, not ready for real experiments.
