from dataclasses import dataclass
from datetime import date, datetime

from core.sm2 import SM2State


@dataclass
class Exam:
    id: int | None
    name: str
    exam_datetime: datetime


@dataclass
class Deck:
    id: int
    name: str
    exam_id: int | None = None
    exam_name: str | None = None
    card_count: int = 0
    due_count: int = 0

    @property
    def label(self) -> str:
        return f"{self.exam_name} / {self.name}" if self.exam_name else self.name


@dataclass
class Card:
    id: int
    deck_id: int
    front: str
    back: str
    next_review: date
    interval: int
    ease: float
    repetitions: int
    image_path: str | None = None

    def to_state(self) -> SM2State:
        return SM2State(self.repetitions, self.interval, self.ease)