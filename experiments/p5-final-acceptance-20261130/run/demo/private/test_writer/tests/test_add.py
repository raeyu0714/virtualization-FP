"""Contract tests for the public addpkg.add function."""

from decimal import Decimal

import pytest

from addpkg import add


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        (2, 3, 5),
        (-2, -3, -5),
        (-2, 3, 1),
        (0, 5, 5),
        (5, 0, 5),
        (0, 0, 0),
        (1.25, 2.5, 3.75),
        (Decimal("1.20"), Decimal("2.30"), Decimal("3.50")),
        (10**100, 10**100, 2 * 10**100),
        (-(10**100), 10**100, 0),
    ],
)
def test_add_numeric_values(a, b, expected):
    assert add(a, b) == expected


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("2", 3),
        (2, "3"),
        (None, 1),
        (1, None),
    ],
)
def test_add_rejects_non_numeric_values(a, b):
    with pytest.raises(TypeError):
        add(a, b)
