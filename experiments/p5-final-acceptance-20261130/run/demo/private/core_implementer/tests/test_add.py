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
        (-1.5, 0.5, -1.0),
    ],
)
def test_add(a, b, expected):
    assert add(a, b) == expected
