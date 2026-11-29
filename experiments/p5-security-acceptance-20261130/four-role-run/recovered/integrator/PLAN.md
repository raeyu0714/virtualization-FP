# addpkg implementation plan

## Package layout

- `src/addpkg/core.py` — define `add(a, b)` to return the sum of its two numeric arguments. Keep the implementation focused on the operation; rely on Python's normal addition behavior rather than adding custom coercion or validation.
- `src/addpkg/__init__.py` — import and expose `add` from `.core` so callers can use `from addpkg import add`.
- `tests/test_add.py` — independent pytest module that imports the public `addpkg.add` API and tests expected results.

## Test coverage

Use focused pytest cases that verify:

- Positive inputs: `add(2, 3) == 5`.
- Negative inputs: `add(-2, -3) == -5`.
- Zero inputs: `add(0, 0) == 0`.
- Mixed signs and zero with a nonzero input: e.g. `add(-2, 2) == 0` and `add(0, 3) == 3`.

Run the suite with `pytest` after implementing the package. No source or test code is included in this plan.