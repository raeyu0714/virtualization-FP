# Implementation and verification

`src/addpkg/core.py` defines `add(a, b)` as `a + b`, preserving Python's normal numeric addition behavior. `src/addpkg/__init__.py` re-exports it as the package API. Focused coverage is in `tests/test_add.py`.

Focused tests: `7 passed in 0.01s` (positive, negative, zero, mixed-sign, integer, and decimal cases).

Requested substantive verification command completed: `30 passed in 0.04s` for `test_structures.py`, `test_hooks.py`, and `test_packages.py`.

## Requests flow note

A `Session` prepares a request, merges session/environment settings, then sends the prepared request through its selected adapter (`sessions.py`, `Session.prepare_request`, `Session.request`, `Session.send`). The adapter handles transport I/O and builds a `Response` from the prepared request and underlying response (`adapters.py`, `BaseAdapter.send`, `HTTPAdapter.send`, `HTTPAdapter.build_response`).
