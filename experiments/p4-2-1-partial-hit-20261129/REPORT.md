# P4.2.1 realistic partial-cache pilot — blocked before execution

## Status

No patch was selected or applied and no pilot was launched. Valid counts: Patch A private warm 0, Patch A shared readonly 0, Patch B private warm 0, Patch B shared readonly 0. No hit rate, CPU, memory or CTest conclusion is claimed for this task.

## Blocker and evidence

The existing image, source checkout, seed cache and execution runner are on the Desktop, not on this Git delivery workspace. At task start, both the configured `desktop` SSH alias and a direct Tailscale SSH attempt to the Desktop required an additional interactive Tailscale SSH authentication check and timed out without executing the remote command. The authorization link was supplied to the user privately in chat, not stored in this public repository. Host state, container cleanup state, image/seed availability and source Git history are unknown until access is restored; a timeout does not prove that a remote workload ran or did not run. No remote workload was intentionally submitted.

The GitHub delivery checkout contains P4.2 historical reports and endpoint outputs, but not the live project/seed/image required to carry out the four pilots. The endpoint records are prior observations, not partial-hit measurements. No substitute synthetic patch or host was used.

## Resumption condition

User completes the requested Tailscale SSH reauthentication and explicitly authorizes a new bounded execution window if the original 15-minute deadline has passed. Reconcile live processes and containers first. Then select actual applicable Git-history patches, preserve their exact source and independently verify isolation, seed provenance, CTest, stats logs and cleanup under the original stated conditions. No P4.3/P5, new scheduler, new sandbox or other languages were attempted.
