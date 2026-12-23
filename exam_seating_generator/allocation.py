"""Give every student a seat: from a seed, from published seats, or a mix of both."""

from __future__ import annotations

import hashlib
import random
from collections import Counter
from dataclasses import dataclass, replace

from .fitting import section_plan
from .models import Assignment, Config, Pin, Room, Student, active_students, parse_seat
from .published import SeatChanges, compare, parse_published, restore, update
from .seats import select_seats


class PinError(ValueError):
    """One pinned seat that cannot be honoured, so that the editor can offer to remove it."""

    def __init__(self, pin: Pin, message: str) -> None:
        super().__init__(message)
        self.pin = pin


@dataclass(frozen=True)
class Allocation:
    """Who sits where. Room counts in this config always match the seats."""

    config: Config
    students: list[Student]
    assignments: list[Assignment]
    changes: SeatChanges | None = None  # Only when there are published seats to compare with.


def allocate(
    config: Config,
    everyone: list[Student],
    published: str | None = None,
    keep_strictly: bool = True,
) -> Allocation:
    """Seat the active students.

    Published seats are reprinted as they are, or, when not kept strictly, kept for
    everyone who still has a usable seat. Then the room counts follow from the seats
    instead of the other way around. Pinned seats apply last and always win.
    """
    saved = None if published is None else parse_published(published)
    fixed_counts = saved is None or keep_strictly
    students = active_students(config, everyone, check_counts=fixed_counts)
    if saved is None:
        assignments = assign(config, students)
    elif keep_strictly:
        assignments = restore(students, saved)
    else:
        assignments = update(config, students, saved)
        config = recount(config, assignments)
    validate_assignments(config, students, assignments)
    if config.pinned_seats:
        assignments = apply_pins(config, assignments, fixed_counts)
        config = recount(config, assignments)
        validate_assignments(config, students, assignments)
    changes = None if saved is None else compare(saved, assignments)
    return Allocation(config, students, assignments, changes)


def recount(config: Config, assignments: list[Assignment]) -> Config:
    totals = Counter(a.room for a in assignments)
    rooms = tuple(replace(room, student_count=totals[room.name]) for room in config.rooms)
    return replace(config, rooms=rooms)


def planned_seats(config: Config, room: Room) -> list[str]:
    """The seats that the seed fills in this room, whoever will sit there."""
    seed = hashlib.sha256(f"{config.seed}:seats:{room.name}".encode()).hexdigest()
    return select_seats(room, random.Random(seed))


def assign(config: Config, students: list[Student]) -> list[Assignment]:
    """Allocate from the seed alone. The same input always gives the same seats."""
    students = sorted(students, key=lambda s: s.student_id)
    random.Random(f"{config.seed}:rooms").shuffle(students)
    section_groups = {
        name: [s for s in students if s.section == name] for name in {s.section for s in students}
    }
    plan = section_plan(config, students) if (config.section_policy != "mixed") else []
    result: list[Assignment] = []
    offset = 0
    for index, room in enumerate(config.rooms):
        seats = planned_seats(config, room)
        if config.section_policy != "mixed":
            name, count = plan[index]
            people = section_groups.get(name, [])[:count]
            section_groups[name] = section_groups.get(name, [])[count:]
        else:
            people = students[offset : offset + room.student_count]
        result.extend(Assignment(s, room.name, seat) for s, seat in zip(people, seats, strict=True))
        offset += room.student_count
    return result


def apply_pins(
    config: Config, assignments: list[Assignment], fixed_counts: bool = True
) -> list[Assignment]:
    """Move pinned students by trading places, so that nobody else moves.

    When room counts are fixed and the pinned seat is free but in another room, the
    student sitting farthest back there takes the old seat.
    """
    people = {a.student.student_id: a.student for a in assignments}
    places = {a.student.student_id: a.place for a in assignments}
    pinned = {pin.student_id for pin in config.pinned_seats}

    def name(pin: Pin) -> str:
        return f"{people[pin.student_id].list_name} ({pin.student_id})"

    def trade_partner(pin: Pin) -> str | None:
        """Whoever has to give up a place so that the room counts stay the same."""
        target = (pin.room, pin.seat)
        for student_id, place in places.items():
            if place == target:
                return student_id
        if places[pin.student_id][0] == pin.room or not fixed_counts:
            return None  # The seat is free, and leaving the old one changes no count.
        others = [i for i, (room, _) in places.items() if room == pin.room and i not in pinned]
        if not others:
            raise PinError(
                pin,
                f"{pin.room} has no student who could trade places with {name(pin)}. "
                "Plan more students in that room, or pin another seat.",
            )
        return max(others, key=lambda i: parse_seat(places[i][1]))

    for pin in config.pinned_seats:
        if pin.student_id not in people:
            raise PinError(
                pin,
                f"Pinned student {pin.student_id} is not taking this exam. Remove that pin.",
            )
        partner, old = trade_partner(pin), places[pin.student_id]
        if config.section_policy != "mixed":
            sections = {people[i].section for i, (room, _) in places.items() if room == pin.room}
            if sections - {people[pin.student_id].section}:
                raise PinError(
                    pin,
                    f"{name(pin)} is pinned to {pin.room}, but another section uses that room.",
                )
        if partner is not None:
            places[partner] = old
        places[pin.student_id] = (pin.room, pin.seat)
    return [Assignment(a.student, *places[a.student.student_id]) for a in assignments]


def validate_assignments(
    config: Config, students: list[Student], assignments: list[Assignment]
) -> None:
    roster = {s.student_id for s in students}
    ids = [a.student.student_id for a in assignments]
    if len(ids) != len(set(ids)):
        raise ValueError("A student has more than one assignment.")
    if set(ids) != roster:
        raise ValueError(
            f"Assignments do not cover the roster. Missing: {sorted(roster - set(ids))}; "
            f"extra: {sorted(set(ids) - roster)}"
        )
    if len({a.place for a in assignments}) != len(assignments):
        raise ValueError("Two students share the same room and seat.")
    usable = {room.name: set(room.available_seats) for room in config.rooms}
    for a in assignments:
        if a.seat not in usable.get(a.room, ()):
            raise ValueError(f"Unavailable seat: {a.room} {a.seat} ({a.student.student_id})")
    for room in config.rooms:
        people = [a.student for a in assignments if a.room == room.name]
        if len(people) != room.student_count:
            raise ValueError(
                f"{room.name}: expected {room.student_count} students; found {len(people)}."
            )
        if config.section_policy != "mixed":
            sections = {s.section for s in people}
            if "" in sections:
                raise ValueError(
                    f"{room.name}: every student needs a section when keeping sections separate."
                )
            if len(sections) > 1:
                raise ValueError(
                    f"{room.name}: students from different sections share a room. "
                    "Generate a fresh allocation or choose the mixed section policy."
                )
            if sections and room.section and sections != {room.section}:
                raise ValueError(
                    f"{room.name}: assignments do not match the configured section "
                    f"{room.section!r}."
                )
    if config.section_policy == "keep_together":
        for section in {s.section for s in students}:
            occupied = {a.room for a in assignments if a.student.section == section}
            if len(occupied) > 1:
                raise ValueError(
                    f"Section {section!r} is split across rooms. "
                    "Each section must stay together in one room."
                )
