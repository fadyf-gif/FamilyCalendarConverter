from __future__ import annotations

import csv
from pathlib import Path

from app.models import ExtractedEvent


def export_csv(events: list[ExtractedEvent], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)

    fields = [
        "title", "start_date", "end_date", "start_time", "end_time",
        "all_day", "location", "description", "category", "calendar_name",
        "recurrence_rule", "approved", "needs_review", "warnings",
        "source_file", "source_page", "raw_text",
    ]

    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()

        for event in events:
            row = event.to_dict()
            writer.writerow({field: row.get(field, "") for field in fields})

    return output_path
