# addpkg Implementation Plan

## Package layout

- `src/addpkg/core.py` — define the implementation of `add(a, b)`, returning the sum of the two supplied numbers.
- `src/addpkg/__init__.py` — expose `add` as the package-level public API by importing it from `core` and listing it in `__all__`.
- `tests/test_add.py` — independent pytest module that imports the public `addpkg.add` API and checks its behavior.

## Test coverage

Use focused pytest test cases for:

- Positive numbers: adding two positive values returns their sum (for example, `2 + 3 == 5`).
- Negative numbers: adding two negative values returns their sum (for example, `-2 + -3 == -5`).
- Zero: adding zero to a positive value returns that value, and adding zero to zero returns zero.

The tests should live separately from the source package and validate the package export, not only the internal `core` module.

## Scope

This plan documents the intended source and test files only. No implementation code is included.
}
