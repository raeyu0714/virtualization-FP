# Plan: `addpkg`

## Package layout

- `src/addpkg/core.py` — define `add(a, b)` as the implementation that returns the sum of its two numeric arguments.
- `src/addpkg/__init__.py` — re-export `add` from `core` so callers can import it from the `addpkg` package.
- `tests/test_add.py` — independent pytest test module importing the public package export and checking addition behavior.

## Test cases

Cover representative positive, negative, and zero inputs, including:

- Positive: `add(2, 3) == 5`
- Negative: `add(-2, -3) == -5` and a mixed-sign case such as `add(-2, 3) == 1`
- Zero: `add(0, 5) == 5`, `add(5, 0) == 5`, and `add(0, 0) == 0`

## Implementation sequence

1. Create `src/addpkg/core.py` with the `add(a, b)` function.
2. Export `add` in `src/addpkg/__init__.py`.
3. Add independent pytest assertions in `tests/test_add.py` for the cases above.
4. Run pytest to verify the tests pass.

No code is implemented as part of this plan.