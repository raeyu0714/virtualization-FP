# Authorized Implementer → Test Writer handoff

Baseline `95bb152d1165134d752a9b621ae8401473d6430d`. This is a narrowly scoped handoff implementation and test, not a complete four-role demo or P5 acceptance. No LLM was called, no full demo or P0–P4 run, and no workspace-wide mode was relaxed.

`source/scoped_handoff.py` enforces independent explicit `required` and `allowed` sets, both exactly `{src/addpkg/__init__.py, src/addpkg/core.py}`, and destination UID/GID 11003:11003. `source/e6_parallel_demo.py` switches the Implementer→Test Writer call to this implementation; `demo.diff` contains the exact call-site change. The older generic `e6_broker_run.handoff` remains unchanged and must not be treated as generally allowlist-safe. No claim is made for other routes through it. The modified demo was not run, as requested.

The source-side scoped Docker helper mounts only the source read-only and uses DAC_READ_SEARCH to read the two explicitly requested paths. It traverses using directory FDs with `O_NOFOLLOW`, checks regular file and size, then streams the validated bytes to the trusted host broker. A separate sink mounts only the destination and runs as non-root 11003:11003 with no capabilities. It uses directory-FD traversal and exclusive, no-follow file creation; delivered files mode 0600 and new directories 0700. No direct worker-to-worker mount is used during transfer. Existing destination targets are rejected rather than overwritten.

## Actual evidence

Prior real Implementer and Test Writer artifacts from `95bb152` were copied to separate UID-owned test workspaces. `test.log` and `test-results.json` record:

- Only the two authorized implementation files delivered, correct hashes, uid/gid 11003:11003 and mode 0600; unrelated source `UNAUTHORIZED.txt` not copied.
- Existing `tests/test_add.py` SHA-256 remains `e7d1c024141fcb1afb7ef72cc474051106ecc0187501e98be27d2f68cb114efc` before/after.
- UID 11003 non-root container executed the original Test Writer suite after transfer: **14 passed**.
- Path traversal and expanded allowlist rejected; source file/directory symlink and destination file/directory symlink rejected, outside sentinel unchanged.
- Independent same-workspace positive control and cross-UID peer read/write denial recorded in `isolation-probe.log` (the peer bind was read-only, so write denial is not independent evidence of UID enforcement).
- `extra.log`: missing required artifact, existing target overwrite, absolute/dot-dot/duplicate-separator/NUL paths, and root target UID rejected.

All tests use actual transferred bytes, not mock Broker responses. Test script exit 0; helper containers were auto-removed and independent Docker readback showed only the unrelated existing `multivibe-desktop`.

## Limits

This is not a general-purpose artifact Broker hardening or proof of sandbox-escape prevention. The source helper uses root with `DAC_READ_SEARCH` scoped to a single readonly source mount. Destination files are created one at a time; a later failure can leave a prior allowed file in the destination (not an atomic multi-file transaction), and cleanup/retry must handle that deliberately. Tests cover specified symlink attacks, not all possible adversarial races or host compromise. The older generic Broker remains present and unchanged for other demo routes. The staged branch's end-to-end four-role model workflow and complete P5 remain unvalidated; user explicitly prohibited running the full demo.
