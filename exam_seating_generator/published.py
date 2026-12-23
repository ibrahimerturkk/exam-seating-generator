"""Work with seats that students have already been told."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from .models import Assignment, Config, Room, Student
from .roster import parse_csv
from .seats import extra_seat


@dataclass(frozen=True)
class PublishedSeats:
    """A saved assignment file, exactly as it was published."""

    columns: frozenset[str]
    seats: list[Assignment]


@dataclass(frozen=True)
class SeatChanges:
    """How an allocation differs from the seats that were published."""

    kept: int
    added: list[Assignment] = field(default_factory=list)
    removed: list[Assignment] = field(default_factory=list)
    moved: list[tuple[Assignment, Assignment]] = field(default_factory=list)
    renamed: list[tuple[Assignment, Assignment]] = field(default_factory=list)

    @property
    def rooms(self) -> set[str]:
        """Rooms whose printed sheets are out of date."""
        pairs = [*self.moved, *self.renamed]
        return {a.room for a in (*self.added, *self.removed, *(a for pair in pairs for a in pair))}

    def report(self, config: Config) -> dict[str, Any]:
        def entry(item: Assignment) -> dict[str, str]:
            student = item.student
            return {
                "student_id": student.student_id,
                "name": student.list_name if student.surname or student.given_name else "",
                "room": item.room,
                "seat": item.seat,
            }

        return {
            "kept": self.kept,
            "added": [entry(a) for a in self.added],
            "removed": [entry(a) for a in self.removed],
            "moved": [
                {**entry(new), "from_room": old.room, "from_seat": old.seat}
                for old, new in self.moved
            ],
            "renamed": [
                {**entry(new), "from_name": entry(old)["name"]} for old, new in self.renamed
            ],
            "rooms_to_reprint": [room.name for room in config.rooms if room.name in self.rooms]
            + sorted(self.rooms - {room.name for room in config.rooms}),
        }


def student_finder(students: list[Student]) -> Callable[[str], Student | None]:
    """Look up IDs, forgiving the leading zeros that spreadsheets drop."""
    exact = {s.student_id: s for s in students}
    totals = Counter(s.student_id.lstrip("0") for s in students)
    shortened = {
        s.student_id.lstrip("0"): s for s in students if totals[s.student_id.lstrip("0")] == 1
    }
    return lambda student_id: exact.get(student_id) or shortened.get(student_id.lstrip("0"))


def parse_published(content: str, label: str = "saved assignments") -> PublishedSeats:
    headers, records = parse_csv(content, label)
    if not {"student_id", "room", "seat"} <= set(headers):
        raise ValueError(
            f"{label} has no student_id, room, and seat columns. Choose the Assignments CSV "
            "from an exam package."
        )
    seats = [
        Assignment(
            Student(
                *(r.get(key, "") for key in ("student_id", "given_name", "surname", "section"))
            ),
            r["room"],
            r["seat"].upper(),
        )
        for r in records
    ]
    if len({a.student.student_id for a in seats}) != len(seats):
        raise ValueError(f"{label}: a student has more than one assignment.")
    if len({a.place for a in seats}) != len(seats):
        raise ValueError(f"{label}: two students share the same room and seat.")
    return PublishedSeats(frozenset(headers), seats)


def restore(students: list[Student], published: PublishedSeats) -> list[Assignment]:
    """Return exactly what was published, or explain what no longer matches."""
    find = student_finder(students)
    result = []
    for old in published.seats:
        student = find(old.student.student_id)
        if student is None:
            raise ValueError(
                f"Saved assignments contain an unknown/excluded student: {old.student.student_id}"
            )
        for key in ("given_name", "surname", "section"):
            if key in published.columns and getattr(old.student, key) != getattr(student, key):
                raise ValueError(
                    f"Saved assignment {key} does not match the roster for {student.student_id}."
                )
        result.append(replace(old, student=student))
    return result


def compare(published: PublishedSeats, assignments: list[Assignment]) -> SeatChanges:
    """List every difference, whatever caused it: the roster, a room, or a pinned seat."""
    find = student_finder([a.student for a in assignments])
    remaining = {a.student.student_id: a for a in assignments}
    kept = 0
    removed, moved, renamed = [], [], []
    for old in published.seats:
        student = find(old.student.student_id)
        if student is None:
            removed.append(old)
            continue
        new = remaining.pop(student.student_id)
        if new.place != old.place:
            moved.append((old, new))
        else:
            kept += 1
        named = {"given_name", "surname"} <= published.columns
        if named and old.student.full_name != student.full_name:
            renamed.append((old, new))
    return SeatChanges(kept, list(remaining.values()), removed, moved, renamed)


def section_rooms(config: Config, seated: list[Assignment]) -> dict[str, str]:
    """Which section each room belongs to, judged by the students already in it."""
    owners = {}
    for room in config.rooms:
        sections = Counter(a.student.section for a in seated if a.room == room.name)
        if sections:
            owners[room.name] = room.section or max(sections, key=lambda s: (sections[s], s))
    if config.section_policy == "keep_together":
        for section in set(owners.values()):
            sizes = Counter(a.room for a in seated if a.student.section == section)
            rooms = [name for name, owner in owners.items() if owner == section]
            home = max(rooms, key=lambda name: sizes[name])
            for name in rooms:
                if name != home:
                    del owners[name]
    return owners


def update(config: Config, students: list[Student], published: PublishedSeats) -> list[Assignment]:
    """Keep every published seat that still works, then seat everyone else around them.

    The planned room counts are ignored, because they cannot fit a changed roster.
    """
    find = student_finder(students)
    usable = {room.name: set(room.available_seats) for room in config.rooms}
    matched, seated = 0, []
    for old in published.seats:
        student = find(old.student.student_id)
        matched += student is not None
        if student is not None and old.seat in usable.get(old.room, ()):
            seated.append(replace(old, student=student))
    if not published.seats or matched * 2 < len(published.seats):
        raise ValueError(
            f"Only {matched} of {len(published.seats)} published seats belong to this student list. "
            "Check that you chose the right student list and the right Assignments CSV."
        )
    separate = config.section_policy != "mixed"
    owners = section_rooms(config, seated) if separate else {}
    if separate:
        seated = [a for a in seated if owners.get(a.room) == a.student.section]
    placed = {a.student.student_id for a in seated}
    waiting = sorted(
        (s for s in students if s.student_id not in placed), key=lambda s: s.student_id
    )
    rng = random.Random(f"{config.seed}:added")
    rng.shuffle(waiting)
    taken = {room.name: [a.seat for a in seated if a.room == room.name] for room in config.rooms}

    def allowed(room: Room, student: Student) -> bool:
        if len(taken[room.name]) >= len(usable[room.name]):
            return False
        if not separate:
            return True
        if config.section_policy == "keep_together" and student.section in owners.values():
            return owners.get(room.name) == student.section
        return room.section in ("", student.section) and (
            owners.get(room.name, student.section) == student.section
        )

    for student in waiting:
        options = [room for room in config.rooms if allowed(room, student)]
        if not options:
            who = f"There is no free seat for {student.full_name} ({student.student_id})"
            if not separate:
                raise ValueError(f"{who}. Add a room or unblock seats.")
            raise ValueError(
                f"{who} in a room for section {student.section}. Add a room, unblock seats, or "
                "make a new plan instead of keeping the published seats."
            )
        # Opening an empty room for one student would need another proctor.
        room = min(
            options,
            key=lambda room: (
                not taken[room.name],
                (len(taken[room.name]) + 1) / len(usable[room.name]),
            ),
        )
        seat = extra_seat(room, taken[room.name], rng)
        taken[room.name].append(seat)
        if separate:
            owners[room.name] = student.section
        seated.append(Assignment(student, room.name, seat))
    return seated
