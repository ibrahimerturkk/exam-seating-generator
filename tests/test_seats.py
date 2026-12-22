"""Seat choices: old seeds must keep their seats, and gaps must be as wide as possible."""

import hashlib
import itertools
import random
from dataclasses import replace

import pytest

from exam_seating_generator.allocation import assign
from exam_seating_generator.models import Room, Student, parse_seat
from exam_seating_generator.seats import extra_seat, runs, select_seats, side_pairs
from tests.test_generator import config


@pytest.mark.parametrize(
    ("policy", "expected"),
    [
        ("front_first", "b0694cddef"),
        ("spread", "e3a11a779e"),
        ("random", "7cd76a4931"),
        ("gaps", "0e395d3833"),
    ],
)
def test_a_seed_gives_the_same_seats_in_every_version(policy: str, expected: str) -> None:
    """A different value here means that reprinting an old exam would move students."""
    students = [Student(f"{i:08d}", "A", "B", str(i % 2)) for i in range(81)]
    rooms = [Room(name, 7, 6, 27, (2, 4), (), policy) for name in "ABC"]
    cfg = replace(config(rooms), seed="seed")
    seats = [(a.student.student_id, a.room, a.seat) for a in assign(cfg, students)]
    assert hashlib.sha256(repr(seats).encode()).hexdigest()[:10] == expected


def side_by_side(room: Room, seats: list[str]) -> int:
    taken = {parse_seat(seat) for seat in seats}
    return sum(
        (row, col + 1) in taken and room.block(col) == room.block(col + 1) for row, col in taken
    )


def in_line(seats: list[str]) -> int:
    taken = {parse_seat(seat) for seat in seats}
    return sum((row + 1, col) in taken for row, col in taken)


def test_gaps_reach_the_fewest_neighbours_that_any_plan_could() -> None:
    rng = random.Random(5)
    for _ in range(80):
        rows, columns = rng.randint(1, 3), rng.randint(1, 4)
        aisles = (rng.randint(1, columns - 1),) if columns > 1 and rng.random() < 0.6 else ()
        whole = Room("A", rows, columns, 0, aisles, (), "gaps")
        blocked = rng.sample(whole.available_seats, rng.randint(0, rows * columns // 3))
        free = [seat for seat in whole.available_seats if seat not in blocked]
        count = rng.randint(0, len(free))
        room = replace(whole, student_count=count, blocked_seats=tuple(blocked))
        seats = select_seats(room, random.Random(rng.random()))
        assert len(set(seats)) == count and set(seats) <= set(free)
        fewest = min(
            side_by_side(room, list(option)) for option in itertools.combinations(free, count)
        )
        assert side_by_side(room, seats) == fewest


def test_gaps_also_avoid_lining_students_up_behind_each_other() -> None:
    room = Room("A", 8, 10, 40, seating_policy="gaps")
    for seed in range(5):
        spread = select_seats(replace(room, seating_policy="spread"), random.Random(seed))
        gaps = select_seats(room, random.Random(seed))
        assert side_by_side(room, gaps) == 0 < side_by_side(room, spread)
        assert in_line(gaps) < in_line(spread) / 2


def test_runs_stop_at_aisles_and_blocked_seats() -> None:
    room = Room("A", 2, 5, 0, (2,), ("2D",))
    assert runs(room) == [
        [(1, 0), (1, 1)],
        [(1, 2), (1, 3), (1, 4)],
        [(2, 0), (2, 1)],
        [(2, 2)],
        [(2, 4)],
    ]
    assert [side_pairs(5, count) for count in range(6)] == [0, 0, 0, 0, 2, 4]


@pytest.mark.parametrize(
    ("policy", "taken", "expected"),
    [
        # The next free place from the board, on the emptier side of the aisle.
        ("front_first", ["1A", "1B", "1C", "1D", "2A"], {"2C", "2D"}),
        # The row with the fewest students.
        ("spread", ["1A", "2A", "2B", "3A"], {"1C", "1D"}),
        # The only place without anyone beside, in front, or behind.
        ("gaps", ["1A", "1D", "3A", "3D"], {"2B", "2C"}),
        ("random", ["1A", "1B", "1C", "1D", "2A", "2B", "2C", "2D", "3A", "3B"], {"3C", "3D"}),
    ],
)
def test_an_extra_student_is_seated_the_way_the_room_was_filled(
    policy: str, taken: list[str], expected: set[str]
) -> None:
    room = Room("A", 3, 4, len(taken), (2,), (), policy)
    chosen = {extra_seat(room, taken, random.Random(seed)) for seed in range(30)}
    assert chosen == expected
