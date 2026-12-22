"""Reproducible seat assignment, section planning, and allocation checks."""

from __future__ import annotations

import hashlib
import random
from collections import Counter
from dataclasses import replace
from functools import lru_cache

from .models import Assignment, Config, Room, Student, parse_seat
from .roster import parse_csv


def active_students(
    config: Config, students: list[Student], check_counts: bool = True
) -> list[Student]:
    unknown = set(config.excluded_student_ids) - {s.student_id for s in students}
    if unknown:
        raise ValueError(f"Excluded ID(s) are not in the roster: {', '.join(sorted(unknown))}")
    excluded = set(config.excluded_student_ids)
    result = [s for s in students if s.student_id not in excluded]
    expected = sum(r.student_count for r in config.rooms)
    if check_counts and len(result) != expected:
        raise ValueError(
            f"Active roster has {len(result)} students, but room student_count values sum to {expected}."
        )
    return result


def section_plan(
    config: Config, students: list[Student], flexible: bool = False
) -> list[tuple[str, int]]:
    """Assign whole rooms to sections; a section may occupy several rooms.

    Fixed plans respect every student_count. The editor's explicit auto-fit action
    instead uses physical capacities and returns counts that fit the roster.
    """
    if any(not s.section for s in students):
        raise ValueError(
            "Every student needs a section when keeping sections separate. Add a section column to the roster."
        )
    totals = Counter(s.section for s in students)
    names = sorted(totals)
    sizes = tuple(totals[name] for name in names)
    limits = [len(r.available_seats) if flexible else r.student_count for r in config.rooms]
    order = sorted(range(len(config.rooms)), key=lambda i: (-limits[i], i))
    for room, limit in zip(config.rooms, limits, strict=True):
        if limit and room.section and room.section not in totals:
            raise ValueError(f"{room.name}: section {room.section!r} is not in the active roster.")
    visited = 0

    @lru_cache(maxsize=100_000)
    def solve(position: int, remaining: tuple[int, ...]) -> tuple[tuple[str, int], ...] | None:
        nonlocal visited
        visited += 1
        if visited > 100_000:
            raise ValueError(
                "Section planning is too complex. Select a section for each room and try again."
            )
        if position == len(order):
            return () if not any(remaining) else None
        if sum(remaining) > sum(limits[i] for i in order[position:]):
            return None
        index = order[position]
        room, limit = config.rooms[index], limits[index]
        candidates = sorted(range(len(names)), key=lambda i: (-remaining[i], names[i]))
        # Sections with equal remaining sizes are interchangeable unless rooms
        # have explicit section choices.
        seen: set[int] = set()
        locked = any(r.section for r in config.rooms)
        for i in candidates:
            if room.section and room.section != names[i]:
                continue
            if not locked and remaining[i] in seen:
                continue
            seen.add(remaining[i])
            count = min(limit, remaining[i]) if flexible else limit
            if not count or count > remaining[i]:
                continue
            if config.section_policy == "keep_together" and (
                remaining[i] != sizes[i] or count != remaining[i]
            ):
                continue
            updated = list(remaining)
            updated[i] -= count
            rest = solve(position + 1, tuple(updated))
            if rest is not None:
                return ((names[i], count), *rest)
        if flexible or not limit:
            rest = solve(position + 1, remaining)
            if rest is not None:
                return ((room.section, 0), *rest)
        return None

    plan = solve(0, sizes)
    if plan is None:
        summary = ", ".join(f"{name}: {totals[name]}" for name in names)
        raise ValueError(
            f"Cannot keep sections separate with these room counts/capacities. Sections: {summary}. Adjust room counts, add rooms, or use auto-fit in the config editor."
        )
    result = [("", 0)] * len(config.rooms)
    for index, value in zip(order, plan, strict=True):
        result[index] = value
    return result


def suggest_rooms(config: Config, students: list[Student]) -> tuple[Room, ...]:
    """Auto-fit counts using real capacities, without silently changing a build."""
    students = active_students(config, students, check_counts=False)
    if config.section_policy != "mixed":
        return tuple(
            replace(room, student_count=count)
            for room, (_section, count) in zip(
                config.rooms, section_plan(config, students, True), strict=True
            )
        )
    counts = [0] * len(config.rooms)
    capacities = [len(r.available_seats) for r in config.rooms]
    for _ in students:
        available = [i for i, count in enumerate(counts) if count < capacities[i]]
        if not available:
            raise ValueError(
                "Not enough available seats for the roster. Add a room or enlarge a grid."
            )
        index = min(available, key=lambda i: (counts[i], i))
        counts[index] += 1
    return tuple(
        replace(room, student_count=count) for room, count in zip(config.rooms, counts, strict=True)
    )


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


def reuse_assignments(
    config: Config, students: list[Student], saved: str, label: str = "saved assignments"
) -> list[Assignment]:
    headers, records = parse_csv(saved, label)
    if not {"student_id", "room", "seat"} <= set(headers):
        raise ValueError("Saved assignments need student_id,room,seat columns.")
    roster = {s.student_id: s for s in students}
    result = []
    for record in records:
        sid = record["student_id"]
        if sid not in roster:
            raise ValueError(f"Saved assignments contain an unknown/excluded student: {sid}")
        student = roster[sid]
        for key in ("given_name", "surname", "section"):
            if key in headers and record[key] != getattr(student, key):
                raise ValueError(f"Saved assignment {key} does not match the roster for {sid}.")
        result.append(Assignment(student, record["room"], record["seat"]))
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
