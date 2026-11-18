from dataclasses import dataclass
from datetime import date, timedelta
from enum import IntEnum

MIN_EASE = 1.3


class Rating(IntEnum):
    """4 buttons, reflect to 0-5 quality scale of SM-2."""
    AGAIN = 1
    HARD = 3
    GOOD = 4
    EASY = 5


@dataclass(frozen=True)
class SM2State:
    repetitions: int = 0
    interval: int = 0      # num of dates
    ease: float = 2.5


def review(
    state: SM2State, rating: Rating, today: date | None = None
) -> tuple[SM2State, date]:
    """Trả về (trạng thái mới, ngày ôn tiếp theo)."""
    today = today or date.today()
    q = int(rating)

    if q < 3:
        # Forget: start at 0, keep at ease (= base SM-2)
        new = SM2State(repetitions=0, interval=1, ease=state.ease)
    else:
        if state.repetitions == 0:
            interval = 1
        elif state.repetitions == 1:
            interval = 6
        else:
            interval = max(1, round(state.interval * state.ease))
        ease = state.ease + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)
        new = SM2State(
            repetitions=state.repetitions + 1,
            interval=interval,
            ease=max(MIN_EASE, ease),
        )
    return new, today + timedelta(days=new.interval)