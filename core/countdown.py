from datetime import datetime


def time_left(exam_datetime: datetime, now: datetime | None = None) -> tuple[int, int, int]:
    now = now or datetime.now()
    seconds = int((exam_datetime - now).total_seconds())
    if seconds <= 0:
        return 0, 0, 0
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    return days, hours, rem // 60


def status_color(days_left: int) -> str:
    if days_left < 1:
        return "red"
    if days_left < 7:
        return "orange"
    return "green"