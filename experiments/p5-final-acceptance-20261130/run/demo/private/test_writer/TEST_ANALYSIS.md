# Test analysis: `add(a, b)`

## Authored cases (`tests/test_add.py`)

- Integer arithmetic: positive values, both-negative values, mixed signs, each operand as zero, and both operands zero.
- Decimal arithmetic: binary floating-point values and exact `Decimal` values.
- Large integers: same-sign values beyond typical fixed-width ranges and cancellation of large opposite-sign values.
- Invalid inputs: strings on either side and `None` on either side must raise `TypeError`, consistent with a numeric-arguments contract.

The suite parametrizes these examples into 14 test instances. It imports `add` from the public `addpkg` package export. Per instruction, this suite was not executed; it is reserved for broker-mediated validation after the implementation is delivered.

## Required Requests test command

Command executed exactly as requested:

```text
PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX=/tmp/test-cache PYTHONPATH=/repo/src /tmp/test-venv/bin/python -m pytest -q -o cache_dir=/tmp/test-cache /repo/tests/test_structures.py /repo/tests/test_utils.py
```

Outcome: **240 passed, 13 skipped, 6 warnings in 0.23s**. The warnings were `DeprecationWarning`s from Requests `get_encodings_from_content`; pytest completed successfully.
