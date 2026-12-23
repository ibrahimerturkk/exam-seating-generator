"""Core data types and seat names shared by every module."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, time
from functools import lru_cache

SEATING_POLICIES = ("front_first", "spread", "gaps", "random")
SECTION_POLICIES = ("mixed", "separate_rooms", "keep_together")
PAPER_SIZES = ("auto", "A4", "A3", "A2")
SORT_ORDERS = ("turkish", "unicode")
POSTED_IDS = ("full", "masked")


def column_label(index: int) -> str:
    """Zero-based index -> A, B, ..., Z, AA, AB, ... ."""
    result = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


@lru_cache(maxsize=10_000)
def parse_seat(code: str) -> tuple[int, int]:
    """Seat code -> one-based row and zero-based column."""
    match = re.fullmatch(r"([1-9][0-9]*)([A-Z]+)", code)
    if not match:
        raise ValueError(f"Invalid seat {code!r}; expected a code such as 3B.")
    col = 0
    for char in match[2]:
        col = col * 26 + ord(char) - 64
    return int(match[1]), col - 1


def seat_code(row: int, col: int) -> str:
    return f"{row}{column_label(col)}"


@dataclass(frozen=True)
class Student:
    student_id: str
    given_name: str
    surname: str
    section: str = ""

    @property
    def full_name(self) -> str:
        return f"{self.given_name} {self.surname}"

    @property
    def list_name(self) -> str:
        return f"{self.surname}, {self.given_name}"


@dataclass(frozen=True)
class Room:
    name: str
    rows: int
    columns: int
    student_count: int
    aisles_after: tuple[int, ...] = ()
    blocked_seats: tuple[str, ...] = ()
    seating_policy: str = "front_first"
    paper_size: str = "auto"
    section: str = ""

    @property
    def available_seats(self) -> list[str]:
        blocked = set(self.blocked_seats)
        return [
            seat_code(r, c)
            for r in range(1, self.rows + 1)
            for c in range(self.columns)
            if seat_code(r, c) not in blocked
        ]

    def block(self, col: int) -> int:
        """Which table block a column belongs to, counted from the left."""
        return sum(col >= boundary for boundary in self.aisles_after)


@dataclass(frozen=True)
class Pin:
    """A student who must sit in a particular seat, whatever the seed decides."""

    student_id: str
    room: str
    seat: str


@dataclass(frozen=True)
class Config:
    course: str
    exam_title: str
    date: date
    time: time
    seed: str
    filename_prefix: str
    rooms: tuple[Room, ...]
    sort_order: str = "turkish"
    excluded_student_ids: tuple[str, ...] = ()
    section_policy: str = "mixed"
    posted_ids: str = "full"
    pinned_seats: tuple[Pin, ...] = ()


@dataclass(frozen=True)
class Assignment:
    student: Student
    room: str
    seat: str

    @property
    def place(self) -> tuple[str, str]:
        return self.room, self.seat


def active_students(
    config: Config, students: list[Student], check_counts: bool = True
) -> list[Student]:
    unknown = set(config.excluded_student_ids) - {s.student_id for s in students}
    if unknown:
        raise ValueError(
            f"Excluded student IDs are not in the student list: {', '.join(sorted(unknown))}."
        )
    excluded = set(config.excluded_student_ids)
    result = [s for s in students if s.student_id not in excluded]
    expected = sum(r.student_count for r in config.rooms)
    if check_counts and len(result) != expected:
        raise ValueError(
            f"Active roster has {len(result)} students, but room student_count values sum to {expected}."
        )
    return result
