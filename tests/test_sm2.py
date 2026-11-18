from datetime import date

import pytest

from core.sm2 import MIN_EASE, Rating, SM2State, review

TODAY = date(2026, 11, 18)


def test_first_good_review():
    state, due = review(SM2State(), Rating.GOOD, TODAY)
    assert (state.repetitions, state.interval) == (1, 1)
    assert state.ease == pytest.approx(2.5)
    assert due == date(2026, 11, 19)


def test_interval_progression():
    state, intervals = SM2State(), []
    for _ in range(3):
        state, _due = review(state, Rating.GOOD, TODAY)
        intervals.append(state.interval)
    assert intervals == [1, 6, 15]


def test_again_resets_but_keeps_ease():
    state, due = review(SM2State(5, 30, 2.2), Rating.AGAIN, TODAY)
    assert (state.repetitions, state.interval) == (0, 1)
    assert state.ease == pytest.approx(2.2)
    assert due == date(2026, 11, 19)


def test_hard_lowers_ease_but_still_advances():
    state, _ = review(SM2State(), Rating.HARD, TODAY)
    assert state.ease == pytest.approx(2.36)
    assert state.repetitions == 1


def test_easy_raises_ease():
    state, _ = review(SM2State(), Rating.EASY, TODAY)
    assert state.ease == pytest.approx(2.6)


def test_ease_never_below_minimum():
    state, _ = review(SM2State(3, 10, 1.35), Rating.HARD, TODAY)
    assert state.ease == pytest.approx(MIN_EASE)