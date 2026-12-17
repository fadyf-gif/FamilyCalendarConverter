"""Create the made-up starter samples in tests/fixtures (no real people).

Real schedules are the samples that matter: add them by hand as described in
tests/fixtures/README.md. These synthetic ones keep the scorecard meaningful
until enough real ones exist, and cover every supported file type.

    python -m tests.fixtures.make_synthetic
"""
from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent

ACTIVITIES = [
    ("Soccer Practice", date(2027, 1, 4), "18:00", "19:30", "Community Centre"),
    ("Piano Lesson", date(2027, 1, 5), "16:00", "16:45", "Music Studio"),
    ("PA Day - No School", date(2027, 1, 15), "", "", ""),
    ("Dentist Appointment", date(2027, 1, 19), "09:30", "10:15", "Main Street Dental"),
    ("Swim Lesson", date(2027, 1, 23), "10:00", "10:45", "Aquatic Centre"),
    ("Winter Concert", date(2027, 1, 28), "18:30", "20:00", "School Gym"),
    ("Family Day", date(2027, 2, 15), "", "", ""),
    ("Science Fair", date(2027, 2, 24), "13:00", "15:00", "Library"),
]


def twelve_hour(text: str) -> str:
    hour, minute = map(int, text.split(":"))
    return f"{(hour - 1) % 12 + 1}:{minute:02d} {'AM' if hour < 12 else 'PM'}"


def long_date(day: date) -> str:
    return f"{day:%A}, {day:%B} {day.day}, {day.year}"


def expected(items, staff=()) -> dict:
    events = []
    for title, day, start, end, *rest in items:
        event = {"title": title, "date": day.isoformat()}
        if start:
            event.update(start=start, end=end)
        if rest and rest[0]:
            event["location"] = rest[0]
        events.append(event)
    data = {"events": events}
    if staff:
        data["staff_names"] = list(staff)
    return data


def save(name: str, spec: dict) -> Path:
    folder = ROOT / name
    folder.mkdir(exist_ok=True)
    (folder / "expected.json").write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    return folder


def make_csv() -> None:
    folder = save("synthetic-activities-csv", expected(ACTIVITIES))
    with open(folder / "source.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Date", "Event", "Time", "Location"])
        for title, day, start, end, place in ACTIVITIES:
            time_text = f"{twelve_hour(start)} - {twelve_hour(end)}" if start else "All day"
            writer.writerow([day.isoformat(), title, time_text, place])


def make_xlsx() -> None:
    from openpyxl import Workbook

    folder = save("synthetic-activities-xlsx", expected(ACTIVITIES))
    book = Workbook()
    sheet = book.active
    sheet.append(["Date", "Event", "Start", "End", "Location"])
    for title, day, start, end, place in ACTIVITIES:
        sheet.append([day, title, twelve_hour(start) if start else "All day",
                      twelve_hour(end) if end else "", place])
    book.save(folder / "source.xlsx")


def make_docx() -> None:
    from docx import Document

    folder = save("synthetic-activities-docx", expected(ACTIVITIES))
    document = Document()
    document.add_heading("Winter Family Schedule")
    table = document.add_table(rows=1, cols=4)
    for cell, value in zip(table.rows[0].cells, ("Date", "Event", "Time", "Location")):
        cell.text = value
    for title, day, start, end, place in ACTIVITIES:
        time_text = f"{twelve_hour(start)} - {twelve_hour(end)}" if start else "All day"
        for cell, value in zip(table.add_row().cells, (long_date(day), title, time_text, place)):
            cell.text = value
    document.save(folder / "source.docx")


def make_pdf_list() -> None:
    import fitz

    folder = save("synthetic-newsletter-pdf", expected(ACTIVITIES))
    document = fitz.open()
    page = document.new_page()
    y = 72
    page.insert_text((72, y), "School and Family Dates - Winter 2027", fontsize=16)
    y += 36
    for title, day, start, end, place in ACTIVITIES:
        when = f"{twelve_hour(start)} - {twelve_hour(end)}" if start else "All day"
        line = f"{long_date(day)}  {title}  {when}" + (f"  {place}" if place else "")
        page.insert_text((72, y), line, fontsize=11)
        y += 22
    document.save(folder / "source.pdf")


def rota_events() -> list[tuple]:
    start = date(2026, 6, 28)
    items = []
    for offset in range(14):
        day = start + timedelta(days=offset)
        items.append(("Pharmacy Shift \u2013 Jordan", day, "08:00", "16:00"))
        items.append(("Pharmacy Shift \u2013 Morgan", day, "16:00", "00:00"))
    items.append(("Canada Day", date(2026, 7, 1), "", ""))
    return items


def make_rota_photos() -> None:
    from PIL import Image, ImageFilter

    from tests.sample_calendar import draw_sample

    clean = draw_sample()
    folder = save("synthetic-rota-photo-clean", expected(rota_events(), staff=("Jordan", "Morgan")))
    clean.save(folder / "source.png")

    # What a phone photo of a printout looks like: tilted, soft, compressed.
    rough = clean.rotate(1.5, resample=Image.BICUBIC, expand=True, fillcolor="white")
    rough = rough.filter(ImageFilter.GaussianBlur(0.8))
    rough = rough.resize((int(rough.width * 0.85), int(rough.height * 0.85)), Image.LANCZOS)
    folder = save("synthetic-rota-photo-tilted", expected(rota_events(), staff=("Jordan", "Morgan")))
    rough.convert("RGB").save(folder / "source.jpg", quality=60)

    # A worse photo: steeper tilt, a shadow across the page, lower resolution.
    import numpy as np

    worse = clean.rotate(-3.5, resample=Image.BICUBIC, expand=True, fillcolor="white")
    shade = np.linspace(1.0, 0.62, worse.width, dtype=np.float32)[None, :, None]
    worse = Image.fromarray((np.asarray(worse, dtype=np.float32) * shade).astype(np.uint8))
    worse = worse.filter(ImageFilter.GaussianBlur(1.1))
    worse = worse.resize((int(worse.width * 0.72), int(worse.height * 0.72)), Image.LANCZOS)
    folder = save("synthetic-rota-photo-shadow", expected(rota_events(), staff=("Jordan", "Morgan")))
    worse.convert("RGB").save(folder / "source.jpg", quality=45)


def main() -> None:
    make_csv()
    make_xlsx()
    make_docx()
    make_pdf_list()
    make_rota_photos()
    print("Synthetic samples written to", ROOT)


if __name__ == "__main__":
    main()
