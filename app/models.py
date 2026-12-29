from __future__ import annotations

import uuid
from dataclasses import dataclass, field, asdict
from datetime import date, time
from enum import Enum
from typing import Optional


class EventCategory(str, Enum):
    SCHOOL = "School"
    HOLIDAY = "Holidays"
    SPORTS = "Sports"
    MEDICAL = "Medical appointments"
    FAMILY = "Family"
    ACTIVITIES = "Activities"
    OTHER = "Other"


@dataclass
class ExtractedEvent:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    title: str = ""
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    all_day: bool = False
    location: str = ""
    description: str = ""
    category: EventCategory = EventCategory.OTHER
    calendar_name: str = "Family"
    recurrence_rule: str = ""
    approved: bool = True
    needs_review: bool = False
    warnings: list[str] = field(default_factory=list)
    source_file: str = ""
    source_page: Optional[int] = None
    raw_text: str = ""
    # 0-1: how sure the reader is that this event was read correctly.
    confidence: float = 1.0

    @property
    def is_multi_day(self) -> bool:
        return bool(
            self.start_date
            and self.end_date
            and self.end_date > self.start_date
        )

    def to_dict(self) -> dict:
        data = asdict(self)
        data["category"] = self.category.value
        data["start_date"] = self.start_date.isoformat() if self.start_date else ""
        data["end_date"] = self.end_date.isoformat() if self.end_date else ""
        data["start_time"] = self.start_time.isoformat() if self.start_time else ""
        data["end_time"] = self.end_time.isoformat() if self.end_time else ""
        data["warnings"] = "; ".join(self.warnings)
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "ExtractedEvent":
        data = dict(data)
        data["category"] = EventCategory(data.get("category", "Other"))

        for key in ("start_date", "end_date"):
            value = data.get(key)
            data[key] = date.fromisoformat(value) if value else None

        for key in ("start_time", "end_time"):
            value = data.get(key)
            data[key] = time.fromisoformat(value) if value else None

        warnings = data.get("warnings", [])
        if isinstance(warnings, str):
            warnings = [
                warning.strip()
                for warning in warnings.split(";")
                if warning.strip()
            ]

        data["warnings"] = warnings
        try:
            data["confidence"] = float(data.get("confidence", 1.0) or 1.0)
        except (TypeError, ValueError):
            data["confidence"] = 1.0
        known = cls.__dataclass_fields__
        return cls(**{key: value for key, value in data.items() if key in known})
