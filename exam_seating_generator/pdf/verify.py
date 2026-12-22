"""Read finished PDFs back and check every student against the allocation."""

from __future__ import annotations

import io
from collections.abc import Callable, Iterable, Mapping, Sequence

from pypdf import PdfReader

from ..models import Assignment, Room
from ..text import clean

Entry = Callable[[Assignment], str]


def plan_entry(item: Assignment) -> str:
    return f"{item.seat} {item.student.student_id} {item.student.full_name}"


def door_entry(ids: Mapping[str, str]) -> Entry:
    def entry(item: Assignment) -> str:
        student = item.student
        return f"{student.surname} {student.given_name} {ids[student.student_id]} {item.seat}"

    return entry


def finder_entry(ids: Mapping[str, str]) -> Entry:
    def entry(item: Assignment) -> str:
        student = item.student
        name = f"{student.surname} {student.given_name}"
        return f"{name} {ids[student.student_id]} {item.room} {item.seat}"

    return entry


def page_texts(pdf: bytes) -> list[str]:
    return [page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf)).pages]


def searchable(text: str) -> str:
    # Doubled spaces give two adjacent entries a boundary each, so a plain count
    # finds repeated entries as well as missing ones.
    return f" {clean(text)} ".replace(" ", "  ")


def count_entry(text: str, entry: str) -> int:
    return text.count(f" {clean(entry).replace(' ', '  ')} ")


def verify_entries(
    pages: Sequence[str],
    label: str,
    place: str,
    present: Iterable[Assignment],
    absent: Iterable[Assignment],
    entry: Entry,
) -> None:
    """Every present student appears exactly once, and nobody else appears."""
    text = searchable("\n".join(pages))
    for expected, people in ((1, present), (0, absent)):
        for item in people:
            found = count_entry(text, entry(item))
            if found != expected:
                raise ValueError(
                    f"PDF text check failed for {item.student.student_id} in {label}. "
                    f"Expected {expected} complete entries in {place}; found {found}."
                )


def verify_room_pages(
    pages: Sequence[str],
    label: str,
    rooms: Sequence[Room],
    groups: Sequence[list[Assignment]],
    entry: Entry,
    page_counts: Sequence[int] | None = None,
) -> None:
    """Check complete entries exactly once within each room's own pages."""
    counts = page_counts if page_counts is not None else [1] * len(groups)
    if len(counts) != len(groups) or len(rooms) != len(groups) or sum(counts) != len(pages):
        raise ValueError(f"Wrong page count in {label}.")
    offset = 0
    for index, (room, group, count) in enumerate(zip(rooms, groups, counts, strict=True)):
        room_pages = pages[offset : offset + count]
        offset += count
        if count < 1 or any(room.name not in text.splitlines() for text in room_pages):
            raise ValueError(f"Missing room heading for {room.name} in {label}.")
        others = [a for i, people in enumerate(groups) if i != index for a in people]
        verify_entries(room_pages, label, room.name, group, others, entry)
