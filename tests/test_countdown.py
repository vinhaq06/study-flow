from datetime import datetime

from core.countdown import status_color, time_left

EXAM = datetime(2026, 11, 23, 7, 30)


def test_time_left_normal():
    assert time_left(EXAM, now=datetime(2026, 11, 18, 4, 0)) == (5, 3, 30)


def test_time_left_past_returns_zero():
    assert time_left(EXAM, now=datetime(2026, 11, 24)) == (0, 0, 0)


def test_status_color_boundaries():
    assert status_color(0) == "red"
    assert status_color(1) == "orange"
    assert status_color(6) == "orange"
    assert status_color(7) == "green"