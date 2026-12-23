"""Decide how many students, and which section, each room takes."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import replace
from functools import lru_cache
from math import ceil

from .models import Config, Room, Student, active_students

MAX_STEPS = 100_000


class TooComplexError(ValueError):
    """The search gave up before it could prove an answer either way."""


def capacities(config: Config) -> list[int]:
    return [len(room.available_seats) for room in config.rooms]


def match_sections(
    config: Config,
    totals: Mapping[str, int],
    limits: list[int],
    flexible: bool = False,
    max_steps: int = MAX_STEPS,
) -> list[tuple[str, int]] | None:
    """Give whole rooms to sections, or return None when that is impossible.

    A fixed plan fills every room to its limit. A flexible one treats limits as
    maximums. A section may occupy several rooms unless sections stay together.
    """
    names = sorted(totals)
    sizes = tuple(totals[name] for name in names)
    order = sorted(range(len(limits)), key=lambda i: (-limits[i], i))
    # Sections with equal remaining sizes are interchangeable unless rooms have
    # explicit section choices.
    locked = any(room.section for room in config.rooms)
    steps = 0

    @lru_cache(maxsize=MAX_STEPS)
    def solve(position: int, remaining: tuple[int, ...]) -> tuple[tuple[str, int], ...] | None:
        nonlocal steps
        steps += 1
        if steps > max_steps:
            raise TooComplexError(
                "Section planning is too complex. Select a section for each room and try again."
            )
        if position == len(order):
            return () if not any(remaining) else None
        if sum(remaining) > sum(limits[i] for i in order[position:]):
            return None
        room, limit = config.rooms[order[position]], limits[order[position]]
        seen: set[int] = set()
        for i in sorted(range(len(names)), key=lambda i: (-remaining[i], names[i])):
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

    found = solve(0, sizes)
    if found is None:
        return None
    result = [("", 0)] * len(limits)
    for index, value in zip(order, found, strict=True):
        result[index] = value
    return result


def pick_total(rooms: list[int], limits: list[int], target: int) -> list[int] | None:
    """Find rooms whose limits add up to exactly the target."""
    reached: dict[int, tuple[int, int]] = {0: (0, -1)}
    for room in rooms:
        for total in list(reached):
            reached.setdefault(total + limits[room], (total, room))
    if target not in reached:
        return None
    picked = []
    while target:
        target, room = reached[target]
        picked.append(room)
    return picked


def match_by_totals(
    config: Config, totals: Mapping[str, int], limits: list[int]
) -> list[tuple[str, int]] | None:
    """Fill one section at a time. This settles large exams that defeat a full search.

    Small sections choose first, because the large ones can still reach their totals
    in many ways with the rooms that are left. Unlucky choices are retried.
    """
    rng = random.Random("section plan")  # The same exam must always get the same plan.
    for _ in range(300):
        owners = [
            room.section if limit else "" for room, limit in zip(config.rooms, limits, strict=True)
        ]
        free = [i for i, limit in enumerate(limits) if limit and not owners[i]]
        rng.shuffle(free)
        for name in sorted(totals, key=lambda name: (totals[name], name)):
            placed = sum(
                limit for limit, owner in zip(limits, owners, strict=True) if owner == name
            )
            rooms = pick_total(free, limits, totals[name] - placed)
            if rooms is None:
                break
            for i in rooms:
                owners[i] = name
            free = [i for i in free if not owners[i]]
        else:
            if not free:
                return list(zip(owners, limits, strict=True))
    return None


def section_plan(
    config: Config, students: list[Student], flexible: bool = False
) -> list[tuple[str, int]]:
    """Return the section and student count of every room, or explain why none fits.

    Fixed plans respect every student_count. The editor's explicit auto-fit action
    instead uses physical capacities and returns counts that fit the roster.
    """
    if any(not s.section for s in students):
        raise ValueError(
            "Every student needs a section when keeping sections separate. "
            "Add a section column to the student list."
        )
    totals = Counter(s.section for s in students)
    limits = capacities(config) if flexible else [room.student_count for room in config.rooms]
    for room, limit in zip(config.rooms, limits, strict=True):
        if limit and room.section and room.section not in totals:
            raise ValueError(
                f"{room.name} is set to section {room.section}, but no student is in that section."
            )
    try:
        plan = match_sections(config, totals, limits, flexible)
    except TooComplexError:
        if flexible or config.section_policy == "keep_together":
            raise
        plan = match_by_totals(config, totals, limits)
        if plan is None:
            raise
    if plan is None:
        sizes = ", ".join(f"section {name}: {totals[name]}" for name in sorted(totals))
        if flexible:
            raise ValueError(
                f"Cannot keep sections separate in these rooms ({sizes}). "
                "Add a room, unblock seats, or allow mixed sections."
            )
        raise ValueError(
            f"Cannot keep sections separate with these room counts ({sizes}). "
            "Change the counts, or let the editor fit the students to the rooms."
        )
    return plan


def fill_evenly(limits: list[int], count: int) -> list[int]:
    """Split students so that every room ends up about equally full."""
    counts = [0] * len(limits)
    for _ in range(count):
        options = [i for i, limit in enumerate(limits) if counts[i] < limit]
        counts[min(options, key=lambda i: ((counts[i] + 1) / limits[i], i))] += 1
    return counts


def share_rooms(config: Config, students: list[Student]) -> list[str]:
    """Choose a section for each room so that the fullest room is as empty as possible."""
    totals = Counter(s.section for s in students)
    seats = capacities(config)
    plan = section_plan(config, students, flexible=True)
    # Look for the smallest share of taken seats that still works, by asking for
    # room for proportionally more students than there are.
    low, high = 0.0, 1.0
    for _ in range(10):
        share = (low + high) / 2
        needs = {name: ceil(total / share) for name, total in totals.items()}
        try:
            candidate = match_sections(config, needs, seats, flexible=True, max_steps=2_000)
        except TooComplexError:
            candidate = None
        if candidate is None:
            low = share
        else:
            plan, high = candidate, share
    owners = [name if count else "" for name, count in plan]

    def crowding(candidate: list[str]) -> list[float]:
        owned: Counter[str] = Counter()
        for name, capacity in zip(candidate, seats, strict=True):
            owned[name] += capacity
        return sorted((totals[name] / (owned[name] or 0.5) for name in totals), reverse=True)

    def rearranged() -> Iterator[list[str]]:
        for i in range(len(owners)):
            if config.section_policy != "keep_together":
                yield from ([*owners[:i], name, *owners[i + 1 :]] for name in sorted(totals))
            for j in range(i):
                swapped = list(owners)
                swapped[i], swapped[j] = swapped[j], swapped[i]
                yield swapped

    def allowed(candidate: list[str]) -> bool:
        return all(
            not name or room.section in ("", name)
            for name, room in zip(candidate, config.rooms, strict=True)
        )

    # Then hand over spare rooms, and swap rooms while that makes a section less crowded.
    while True:
        better = min(filter(allowed, rearranged()), key=crowding, default=owners)
        if crowding(better) >= crowding(owners):
            return owners
        owners = better


def suggest_rooms(config: Config, students: list[Student]) -> tuple[Room, ...]:
    """Fit counts to the real capacities. Only an explicit auto-fit may change counts."""
    students = active_students(config, students, check_counts=False)
    seats = capacities(config)
    if config.section_policy == "mixed":
        if len(students) > sum(seats):
            raise ValueError(
                f"Not enough seats: {len(students)} students, but only {sum(seats)} seats. "
                "Add a room or unblock seats."
            )
        counts = fill_evenly(seats, len(students))
    else:
        owners = share_rooms(config, students)
        counts = [0] * len(owners)
        for name, total in Counter(s.section for s in students).items():
            rooms = [i for i, owner in enumerate(owners) if owner == name]
            shares = fill_evenly([seats[i] for i in rooms], total)
            for i, share in zip(rooms, shares, strict=True):
                counts[i] = share
    return tuple(
        replace(room, student_count=count) for room, count in zip(config.rooms, counts, strict=True)
    )
