from __future__ import annotations

import json
from pathlib import Path
from typing import Any

APP_DIR = Path.home() / "FamilyCalendarConverter"
SETTINGS_FILE = APP_DIR / "settings.json"
EXPORT_DIR = APP_DIR / "exports"
ARCHIVE_DIR = APP_DIR / "source_data"

DEFAULTS: dict[str, Any] = {
    "timezone": "America/Toronto",
    "preferred_date_format": "auto",
    "default_calendar_name": "Family",
    "tesseract_path": "",
    "ocr_language": "eng",
    "staff_names": [],
    "categories": [
        "School",
        "Holidays",
        "Sports",
        "Medical appointments",
        "Family",
        "Activities",
        "Other",
    ],
    "calendars": [
        {"name": "School calendar", "color": "#2563EB", "enabled": True},
        {"name": "Child 1 activities", "color": "#16A34A", "enabled": True},
        {"name": "Child 2 activities", "color": "#F59E0B", "enabled": True},
        {"name": "Family appointments", "color": "#DC2626", "enabled": True},
        {"name": "Holidays", "color": "#7C3AED", "enabled": True},
    ],
}


class AppSettings:
    def __init__(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        self.data = json.loads(json.dumps(DEFAULTS))
        self.load()

    def load(self) -> None:
        if not SETTINGS_FILE.exists():
            return

        try:
            stored = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                self.data.update(stored)
        except (OSError, json.JSONDecodeError):
            pass

    def save(self) -> None:
        SETTINGS_FILE.write_text(
            json.dumps(self.data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value
        self.save()
