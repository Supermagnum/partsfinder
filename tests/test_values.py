import pytest

from partsfinder.values import parse_capacitance_farads, parse_resistance_ohms


@pytest.mark.parametrize(
    "text,expected",
    [
        ("10pF", 1e-11),
        ("10p", 1e-11),
        ("100n", 1e-7),
        ("0.1uF", 1e-7),
        ("1e-11", 1e-11),
    ],
)
def test_parse_capacitance(text, expected):
    assert parse_capacitance_farads(text) == pytest.approx(expected)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("10k", 10000),
        ("4k7", 4700),
        ("2R2", 2.2),
        ("100", 100),
        ("100m", 0.1),
        ("1M", 1e6),
    ],
)
def test_parse_resistance(text, expected):
    assert parse_resistance_ohms(text) == pytest.approx(expected)
