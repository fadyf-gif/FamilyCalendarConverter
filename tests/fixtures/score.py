"""Score the reader against real-world sample documents.

Each folder in tests/fixtures holds one sample:

    tests/fixtures/<name>/source.<pdf|docx|xlsx|csv|jpg|png|tif>
    tests/fixtures/<name>/expected.json

expected.json lists the events a person would type in by hand:

    {"staff_names": ["Jordan"],            # optional, as in Settings
     "events": [{"title": "Swim lesson", "date": "2027-01-04",
                 "start": "18:00", "end": "19:00"}]}

"start"/"end" are left out for all-day events; "location" is optional and,
when given, must match too. An extracted event counts as
correct when its date, start and end times match and its title is nearly the
same (fuzzy match that forgives a letter or two of OCR noise, but not extra
words such as the weekday or the time left in the title).

    python -m tests.fixtures.score             # print the scorecard
    python -m tests.fixtures.score --check     # fail if any sample got worse
    python -m tests.fixtures.score --update    # accept the current scores
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from rapidfuzz import fuzz

from app.extraction.document_reader import read_document
from app.extraction.event_extractor import extract_events

ROOT = Path(__file__).resolve().parent
BASELINE = ROOT / "baseline.json"
TITLE_MATCH = 85
TOLERANCE = 0.0001


@dataclass
class Score:
    name: str
    expected: int
    found: int
    correct: int
    error: str = ""

    @property
    def recall(self) -> float:
        return self.correct / self.expected if self.expected else 1.0

    @property
    def precision(self) -> float:
        return self.correct / self.found if self.found else (1.0 if not self.expected else 0.0)

    @property
    def f1(self) -> float:
        total = self.recall + self.precision
        return 2 * self.recall * self.precision / total if total else 0.0


def _title(text: str) -> str:
    return " ".join(text.lower().replace("–", " ").replace("-", " ").split())


def _matches(expected: dict, event) -> bool:
    if not event.start_date or event.start_date.isoformat() != expected["date"]:
        return False
    start = event.start_time.strftime("%H:%M") if event.start_time and not event.all_day else ""
    if start != expected.get("start", ""):
        return False
    if "end" in expected:
        end = event.end_time.strftime("%H:%M") if event.end_time else ""
        if end != expected["end"]:
            return False
    if expected.get("location") and fuzz.ratio(_title(expected["location"]), _title(event.location or "")) < TITLE_MATCH:
        return False
    wanted, got = _title(expected["title"]), _title(event.title)
    return fuzz.token_sort_ratio(wanted, got) >= TITLE_MATCH


def score_fixture(folder: Path) -> Score:
    spec = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    expected = spec["events"]
    sources = [p for p in folder.iterdir() if p.stem == "source"]
    if len(sources) != 1:
        return Score(folder.name, len(expected), 0, 0, "needs exactly one source.* file")
    try:
        result = read_document(sources[0], staff_names=tuple(spec.get("staff_names", ())))
        events = extract_events(result.pages, str(sources[0]), spec.get("date_format", "auto"))
    except Exception as error:  # a crash scores zero, it must not stop the run
        return Score(folder.name, len(expected), 0, 0, repr(error))

    unused = list(events)
    correct = 0
    for item in expected:
        match = next((event for event in unused if _matches(item, event)), None)
        if match is not None:
            unused.remove(match)
            correct += 1
    return Score(folder.name, len(expected), len(events), correct)


def run(names: list[str] | None = None) -> list[Score]:
    folders = sorted(p for p in ROOT.iterdir() if (p / "expected.json").exists())
    if names:
        folders = [p for p in folders if p.name in names]
    return [score_fixture(folder) for folder in folders]


def report(scores: list[Score]) -> str:
    lines = [f"{'Sample':32} {'Expected':>8} {'Found':>6} {'Correct':>8} {'Recall':>7} {'Precision':>9}"]
    for s in scores:
        lines.append(f"{s.name:32} {s.expected:8} {s.found:6} {s.correct:8} {s.recall:7.0%} {s.precision:9.0%}"
                     + (f"  ERROR {s.error}" if s.error else ""))
    expected = sum(s.expected for s in scores)
    found = sum(s.found for s in scores)
    correct = sum(s.correct for s in scores)
    lines.append(f"{'TOTAL':32} {expected:8} {found:6} {correct:8} "
                 f"{correct / max(expected, 1):7.0%} {correct / max(found, 1):9.0%}")
    return "\n".join(lines)


def regressions(scores: list[Score]) -> list[str]:
    if not BASELINE.exists():
        return []
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    problems = []
    for s in scores:
        before = baseline.get(s.name)
        if before is None:
            continue
        for metric in ("recall", "precision"):
            if getattr(s, metric) + TOLERANCE < before[metric]:
                problems.append(f"{s.name}: {metric} fell from {before[metric]:.0%} to {getattr(s, metric):.0%}")
    return problems


def update_baseline(scores: list[Score]) -> None:
    data = {s.name: {"recall": round(s.recall, 4), "precision": round(s.precision, 4)} for s in scores}
    BASELINE.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="only score these samples")
    parser.add_argument("--check", action="store_true", help="exit 1 if any sample got worse than baseline.json")
    parser.add_argument("--update", action="store_true", help="save the current scores as the new baseline")
    args = parser.parse_args()

    scores = run(args.names)
    print(report(scores))
    if args.update:
        update_baseline(scores)
        print(f"\nBaseline saved to {BASELINE}")
    if args.check:
        problems = regressions(scores)
        if problems:
            print("\nGot worse:\n  " + "\n  ".join(problems))
            return 1
        print("\nNo sample got worse.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
