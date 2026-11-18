from dataclasses import dataclass
from datetime import datetime

@dataclass
class Exam:
    id: int | None
    name: str
    exam_datetime: datetime