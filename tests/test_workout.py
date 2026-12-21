"""Tests for workout.parse_line, which turns one typed line into a list of sets."""
import pytest

from workout import parse_line


def sets(*pairs):
    return [{"kg": kg, "reps": reps} for kg, reps in pairs]


@pytest.mark.parametrize("line, expected", [
    ("40x10,9,8", sets((40, 10), (40, 9), (40, 8))),
    ("40kg x 10, 9", sets((40, 10), (40, 9))),
    ("12.5x8", sets((12.5, 8))),
    ("40×10", sets((40, 10))),
    ("40*10", sets((40, 10))),
    ("2. 40x10,9", sets((40, 10), (40, 9))),  # numbered like the list the bot shows
])
def test_kg(line, expected):
    assert parse_line(line) == expected


@pytest.mark.parametrize("line, expected", [
    ("100lbx8,7", sets((45.5, 8), (45.5, 7))),  # 100 / 2.2 = 45.45, rounded to 1 decimal
    ("22 lbs x 12", sets((10, 12))),
    ("55LBx5", sets((25, 5))),
])
def test_lb_is_converted_to_kg(line, expected):
    assert parse_line(line) == expected


@pytest.mark.parametrize("line, expected", [
    ("40x10 35x8,8", sets((40, 10), (35, 8), (35, 8))),
    ("40x10 / 35x8", sets((40, 10), (35, 8))),
    ("40x10; 35x8", sets((40, 10), (35, 8))),
    ("40kgx10 44lbx8", sets((40, 10), (20, 8))),  # kg and lb in the same line
])
def test_mixed_weights(line, expected):
    assert parse_line(line) == expected


@pytest.mark.parametrize("line", ["-", "–", "skip", "x", "", "   "])
def test_skipped_exercise_gives_no_sets(line):
    assert parse_line(line) == []


@pytest.mark.parametrize("line", [
    "chest press felt good",
    "40",
    "40x",
    "x10",
    "40x10 felt easy",
    "warm up 40x10",
    "40x10 then 35x8",
])
def test_invalid_line_gives_none(line):
    """None means "not in this format", so the bot passes the text to the AI instead."""
    assert parse_line(line) is None
