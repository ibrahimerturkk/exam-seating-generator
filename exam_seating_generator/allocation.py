"""Reproducible seat assignment, saved seats, and allocation checks."""

from __future__ import annotations

import hashlib
import random
from collections import Counter
from collections.abc import Callable

from .fitting import section_plan
from .models import Assignment, Config, Room, Student, parse_seat
from .roster import parse_csv


def select_seats(room: Room, rng: random.Random) -> list[str]:
    available = room.available_seats
    needed = room.student_count
    selected: list[str] = []
    if room.seating_policy == "random":
        return rng.sample(available, needed)
    if room.seating_policy == "front_first":
        for row in range(1, room.rows + 1):
            candidates = [s for s in available if parse_seat(s)[0] == row]
            if len(candidates) <= needed:
                selected.extend(candidates)
                needed -= len(candidates)
            else:
                # Fill a partial row across the table blocks before doubling up.
                while needed:
                    loads = {room.block(parse_seat(s)[1]): 0 for s in candidates}
                    for s in selected:
                        r, c = parse_seat(s)
                        if r == row and room.block(c) in loads:
                            loads[room.block(c)] += 1
                    minimum = min(loads.values())
                    seat = rng.choice(
                        [s for s in candidates if loads[room.block(parse_seat(s)[1])] == minimum]
                    )
                    selected.append(seat)
                    candidates.remove(seat)
                    needed -= 1
            if not needed:
                break
    else:  # spread: balance occupied seats across available rows and table blocks.
        remaining = list(available)
        while len(selected) < needed:
            rows = {parse_seat(s)[0] for s in remaining}
            row_loads = {r: sum(parse_seat(s)[0] == r for s in selected) for r in rows}
            minimum = min(row_loads.values())
            row = rng.choice(sorted(r for r in rows if row_loads[r] == minimum))
            candidates = [s for s in remaining if parse_seat(s)[0] == row]
            loads = {room.block(parse_seat(s)[1]): 0 for s in candidates}
            for s in selected:
                r, c = parse_seat(s)
                if r == row and room.block(c) in loads:
                    loads[room.block(c)] += 1
            minimum = min(loads.values())
            seat = rng.choice(
                [s for s in candidates if loads[room.block(parse_seat(s)[1])] == minimum]
            )
            selected.append(seat)
            remaining.remove(seat)
    rng.shuffle(selected)
    return selected


def assign(config: Config, students: list[Student]) -> list[Assignment]:
    students = sorted(students, key=lambda s: s.student_id)
    random.Random(f"{config.seed}:rooms").shuffle(students)
    section_groups = {
        name: [s for s in students if s.section == name] for name in {s.section for s in students}
    }
    plan = section_plan(config, students) if (config.section_policy != "mixed") else []
    result: list[Assignment] = []
    offset = 0
    for index, room in enumerate(config.rooms):
        seed = hashlib.sha256(f"{config.seed}:seats:{room.name}".encode()).hexdigest()
        seats = select_seats(room, random.Random(seed))
        if config.section_policy != "mixed":
            name, count = plan[index]
            people = section_groups.get(name, [])[:count]
            section_groups[name] = section_groups.get(name, [])[count:]
        else:
            people = students[offset : offset + room.student_count]
        result.extend(Assignment(s, room.name, seat) for s, seat in zip(people, seats, strict=True))
        offset += room.student_count
    validate_assignments(config, students, result)
    return result


def student_finder(students: list[Student]) -> Callable[[str], Student | None]:
    """Look up IDs, forgiving the leading zeros that spreadsheets drop."""
    exact = {s.student_id: s for s in students}
    totals = Counter(s.student_id.lstrip("0") for s in students)
    shortened = {
        s.student_id.lstrip("0"): s for s in students if totals[s.student_id.lstrip("0")] == 1
    }
    return lambda student_id: exact.get(student_id) or shortened.get(student_id.lstrip("0"))


def reuse_assignments(
    config: Config, students: list[Student], saved: str, label: str = "saved assignments"
) -> list[Assignment]:
    """Reprint exactly what was published, or explain what no longer matches."""
    headers, records = parse_csv(saved, label)
    if not {"student_id", "room", "seat"} <= set(headers):
        raise ValueError("Saved assignments need student_id,room,seat columns.")
    find = student_finder(students)
    result = []
    for record in records:
        student = find(record["student_id"])
        if student is None:
            raise ValueError(
                f"Saved assignments contain an unknown/excluded student: {record['student_id']}"
            )
        for key in ("given_name", "surname", "section"):
            if key in headers and record[key] != getattr(student, key):
                raise ValueError(
                    f"Saved assignment {key} does not match the roster for {student.student_id}."
                )
        result.append(Assignment(student, record["room"], record["seat"].upper()))
    validate_assignments(config, students, result)
    return result


def validate_assignments(
    config: Config, students: list[Student], assignments: list[Assignment]
) -> None:
    roster = {s.student_id for s in students}
    ids = [a.student.student_id for a in assignments]
    if len(ids) != len(set(ids)):
        raise ValueError("A student has more than one assignment.")
    if set(ids) != roster:
        raise ValueError(
            f"Assignments do not cover the roster. Missing: {sorted(roster - set(ids))}; extra: {sorted(set(ids) - roster)}"
        )
    if len({(a.room, a.seat) for a in assignments}) != len(assignments):
        raise ValueError("Two students share the same room and seat.")
    rooms = {r.name: r for r in config.rooms}
    for a in assignments:
        if a.room not in rooms or a.seat not in rooms[a.room].available_seats:
            raise ValueError(f"Unavailable seat: {a.room} {a.seat} ({a.student.student_id})")
    for room in config.rooms:
        actual = sum(a.room == room.name for a in assignments)
        if actual != room.student_count:
            raise ValueError(
                f"{room.name}: expected {room.student_count} students; found {actual}."
            )
        if config.section_policy != "mixed":
            sections = {a.student.section for a in assignments if a.room == room.name}
            if "" in sections:
                raise ValueError(
                    f"{room.name}: every student needs a section when keeping sections separate."
                )
            if len(sections) > 1:
                raise ValueError(
                    f"{room.name}: students from different sections share a room. Generate a fresh allocation or choose the mixed section policy."
                )
            if sections and room.section and sections != {room.section}:
                raise ValueError(
                    f"{room.name}: assignments do not match the configured section {room.section!r}."
                )
    if config.section_policy == "keep_together":
        for section in {s.section for s in students}:
            occupied = {a.room for a in assignments if a.student.section == section}
            if len(occupied) > 1:
                raise ValueError(
                    f"Section {section!r} is split across rooms. Each section must stay together in one room."
                )
