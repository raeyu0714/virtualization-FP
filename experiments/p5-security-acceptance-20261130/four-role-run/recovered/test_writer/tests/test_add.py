import pytest

from addpkg import add


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        (2, 3, 5),
        (-2, -3, -5),
        (-2, 3, 1),
        (0, 0, 0),
        (0, 3, 3),
        (-4, 4, 0),
        (1.25, 2.5, 3.75),
        (-1.5, 0.5, -1.0),
        (10**100, 10**100, 2 * 10**100),
    ],
)
def test_add_numeric_values(a, b, expected):
    assert add(a, b) == expected


@pytest.mark.parametrize(
    ("a", "b"),
    [("1", 2), (2, None), (object(), 1)],
)
def test_add_rejects_values_unsupported_by_python_addition(a, b):
    with pytest.raises(TypeError):
        add(a, b)
