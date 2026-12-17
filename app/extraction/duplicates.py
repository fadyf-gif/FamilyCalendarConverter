from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz

from app.models import ExtractedEvent


@dataclass
class DuplicateGroup:
    primary: ExtractedEvent
    duplicates: list[ExtractedEvent]
    similarity: int


def find_duplicates(
    events: list[ExtractedEvent],
    threshold: int = 88,
) -> list[DuplicateGroup]:
    groups: list[DuplicateGroup] = []
    processed: set[str] = set()

    for index, event in enumerate(events):
        if event.id in processed:
            continue

        matches: list[ExtractedEvent] = []
        best_similarity = 0

        for other in events[index + 1:]:
            if other.id in processed:
                continue

            if not dates_overlap(event, other):
                continue

            similarity = fuzz.token_sort_ratio(
                normalize_title(event.title),
                normalize_title(other.title),
            )

            if similarity >= threshold:
                matches.append(other)
                best_similarity = max(best_similarity, similarity)

        if matches:
            groups.append(DuplicateGroup(event, matches, best_similarity))
            processed.add(event.id)
            processed.update(item.id for item in matches)

    return groups


def normalize_title(value: str) -> str:
    return " ".join(value.lower().replace("&", "and").split())


def dates_overlap(a: ExtractedEvent, b: ExtractedEvent) -> bool:
    if not a.start_date or not b.start_date:
        return False

    a_end = a.end_date or a.start_date
    b_end = b.end_date or b.start_date
    return a.start_date <= b_end and b.start_date <= a_end
