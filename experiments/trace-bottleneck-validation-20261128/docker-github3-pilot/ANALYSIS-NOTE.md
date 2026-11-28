# GitHub3 pilot failure audit

The recorded comparison's `span_fraction` was computed with a formula error (trace-relative seconds divided by source duration/10), and the first post-0.5s sample is an initialization transient: observed memory was 15.83 MiB vs 284.7 MiB expected. Recompute coverage against the 10.27s accelerated replay interval and evaluate errors from the post-startup steady period. This audit is supplemental; it does not alter frozen gates or authorize continuation.
