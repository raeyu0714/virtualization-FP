# P4.2.1 Patch B shared-readonly closeout attempt

## Status: no new valid run

The previously interrupted Patch B shared-readonly round was not rerun in this window. No new experiment artifact or active project container was found at the 2026-11-29 17:10:51 +0800 readback. The coding session was bounded by a watchdog and its JSON output remained empty at that readback. This does not establish why it did not launch the requested round. No new hit/miss, CTest outcome, cache hash, or resource metric is claimed.

The original pilot artifacts, including three completed records and the interrupted fourth, remain at `experiments/p4-partial-cache-pilots-20261129/`. Prior Patch B shared build completed, but CTest and final hit/integrity evidence were interrupted; it is not an effective fourth comparison. The requested corrected persistence order—save build-stage ccache stats and cgroup metrics before CTest—has not been verified in a new execution. No complete four-arm comparison is claimed.

At cleanup inspection, Docker listed only unrelated `multivibe-desktop`; `systemctl list-units 'arsb-p4pilot-*' --all` listed no experiment slice. The old interrupted round's cleanup record remains in the prior pilot directory. No other treatment, image rebuild, seed rebuild, P4.3, or new workload was launched in this attempt.
