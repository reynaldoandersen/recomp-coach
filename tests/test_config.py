"""Tests for config.parse_times, which reads reminder times from .env."""
from datetime import time

import pytest

from config import TZ, parse_times


@pytest.mark.parametrize("text, expected", [
    ("12:00,19:00", [time(12, 0, tzinfo=TZ), time(19, 0, tzinfo=TZ)]),
    ("12.00, 19.30", [time(12, 0, tzinfo=TZ), time(19, 30, tzinfo=TZ)]),  # dots work too
    ("21:30", [time(21, 30, tzinfo=TZ)]),
    ("", []),
    (" , ", []),
])
def test_reads_times(text, expected):
    assert parse_times(text) == expected


@pytest.mark.parametrize("text", ["noon", "12", "25:00", "12:60", "12:00:00"])
def test_bad_time_stops_with_a_clear_message(text):
    with pytest.raises(SystemExit, match="Use HH:MM"):
        parse_times(text)
