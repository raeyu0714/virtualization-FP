from decimal import Decimal

import pytest

from addpkg import add


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        (2, 3, 5),
        (1, 1, 2),
        (-2, -3, -5),
        (-2, 3, 1),
        (0, 5, 5),
        (5, 0, 5),
        (0, 0, 0),
        (1.25, 2.5, 3.75),
        (-1.5, 0.5, -1.0),
        (Decimal("1.1"), Decimal("2.2"), Decimal("3.3")),
        (10**100, 10**100, 2 * 10**100),
    ],
)
def test_add_numbers(a, b, expected):
    assert add(a, b) == expected


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("1", 2),
        (1, "2"),
        (None, 1),
        (1, None),
        ([], 1),
        (1, []),
        (object(), 2),
        (2, object()),
    ],
)
def test_add_rejects_invalid_types(a, b):
    with pytest.raises(TypeError):
        add(a, b)
