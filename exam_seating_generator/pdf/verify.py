"""Read finished PDFs back and check every student against the allocation."""

from __future__ import annotations

import io
from collections.abc import Callable, Sequence

from pypdf import PdfReader

from ..models import Assignment, Room
from ..text import clean


def plan_entry(item: Assignment) -> str:
    return f"{item.seat} {item.student.student_id} {item.student.full_name}"


def door_entry(item: Assignment) -> str:
    student = item.student
    return f"{student.surname} {student.given_name} {student.student_id} {item.seat}"


def page_texts(pdf: bytes) -> list[str]:
    return [page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf)).pages]


def searchable(text: str) -> str:
    # Doubled spaces give two adjacent entries a boundary each, so a plain count
    # finds repeated entries as well as missing ones.
    return f" {clean(text)} ".replace(" ", "  ")


def count_entry(text: str, entry: str) -> int:
    return text.count(f" {clean(entry).replace(' ', '  ')} ")


def verify_room_pages(
    pdf: bytes,
    label: str,
    rooms: Sequence[Room],
    groups: Sequence[list[Assignment]],
    entry: Callable[[Assignment], str],
    page_counts: Sequence[int] | None = None,
) -> None:
    """Check complete entries exactly once within each room's own pages."""
    texts = page_texts(pdf)
    counts = page_counts if page_counts is not None else [1] * len(groups)
    if len(counts) != len(groups) or len(rooms) != len(groups) or sum(counts) != len(texts):
        raise ValueError(f"Wrong page count in {label}.")
    offset = 0
    everyone = [item for group in groups for item in group]
    for room, group, count in zip(rooms, groups, counts, strict=True):
        room_pages = texts[offset : offset + count]
        offset += count
        if count < 1 or any(room.name not in text.splitlines() for text in room_pages):
            raise ValueError(f"Missing room heading for {room.name} in {label}.")
        text = searchable("\n".join(room_pages))
        here = {a.student.student_id for a in group}
        for item in everyone:
            expected, found = int(item.student.student_id in here), count_entry(text, entry(item))
            if found != expected:
                raise ValueError(
                    f"PDF text check failed for {item.student.student_id} in {label}. "
                    f"Expected {expected} complete name/ID/seat entries in {room.name}; "
                    f"found {found}."
                )
