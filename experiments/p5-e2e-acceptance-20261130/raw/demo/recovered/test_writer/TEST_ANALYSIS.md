# Test analysis

## Authored cases (`tests/test_add.py`)

- Positive integer addition, including `(2, 3) -> 5` and `(1, 1) -> 2`.
- Negative integer addition and mixed-sign addition.
- Zero as either operand and zero plus zero.
- Decimal-valued float addition, including negative/positive operands.
- Exact `Decimal` addition.
- Large integer addition using values far beyond machine-sized integers.
- Invalid operands: strings, `None`, lists, and arbitrary objects; each is expected to raise `TypeError`.
- Tests import `add` from the public `addpkg` package API.

Per instruction, the authored addpkg suite was not executed; validation is reserved for the authorized artifact broker.

## Specified Requests test run

Command:

```text
PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX=/tmp/test-cache PYTHONPATH=/repo/src /tmp/test-venv/bin/python -m pytest -q -o cache_dir=/tmp/test-cache /repo/tests/test_structures.py /repo/tests/test_utils.py
```

Exact outcome:

```text
240 passed, 13 skipped, 6 warnings in 0.23s
```

All six warnings are `DeprecationWarning` notices emitted by `requests.utils.get_encodings_from_content` in `tests/test_utils.py`.
