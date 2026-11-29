# Patch B Shared Read-only: failed start

The sole launch attempt exited **1** before container creation. Its exact command, exit code, stdout (empty), and full stderr are retained in this directory. The runner, executed as `raeyu`, failed to write `runner-snapshot.py` because the newly created output directory was owned by root and mode 755. Its fatal-error handler hit the same permission error. This is an orchestration permission error; no pilot result, cache statistics, build, or CTest is claimed. The explicit stop-on-failure-to-start condition was respected; no retry was made. Docker readback immediately after failure showed only unrelated `multivibe-desktop`.

The previous coding-agent attempt was killed by watchdog with exit 124 and empty JSON; no session output was available to prove why it did not launch. That earlier root cause is **unknown**, and must not be conflated with this attempt's observed permission failure.

One attempted runner change was to insert per-build ccache log stats and resource record before CTest, while selecting only Patch B shared. It was not executed past initialization, so ordering and scientific validity remain unverified. Three earlier successful arms remain in `experiments/p4-partial-cache-pilots-20261129/`; the fourth remains incomplete.
