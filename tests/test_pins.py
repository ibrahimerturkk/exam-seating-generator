"""Pinned seats win over the seed, and nobody moves who does not have to."""

import json
from dataclasses import replace
from typing import Any

import pytest

from exam_seating_generator.allocation import allocate, assign
from exam_seating_generator.config import (
    compact_config,
    config_from_dict,
    config_to_dict,
    config_to_toml,
    parse_config,
)
from exam_seating_generator.models import Config, Pin, Room, parse_seat
from tests.test_config import settings
from tests.test_generator import config, people, saved_text
from tests.test_published import places
from tests.test_sections import section_students

Places = dict[str, tuple[str, str]]


def exam() -> Config:
    return config([Room("A", 3, 4, 7, (2,)), Room("B", 3, 4, 5, (2,)), Room("Empty", 2, 2, 0)])


def pin(cfg: Config, *pins: tuple[str, str, str]) -> Config:
    return replace(cfg, pinned_seats=tuple(Pin(*item) for item in pins))


def seated(cfg: Config) -> Places:
    return places(allocate(cfg, people(12)).assignments)


def moved(before: Places, after: Places) -> set[str]:
    return {student for student in before if before[student] != after[student]}


def in_room(before: Places, room: str) -> list[str]:
    """Students of one room, starting from the board."""
    return sorted(
        (i for i, place in before.items() if place[0] == room),
        key=lambda i: parse_seat(before[i][1]),
    )


def test_a_free_seat_in_the_same_room_moves_only_the_pinned_student() -> None:
    before = seated(exam())
    student = in_room(before, "A")[0]
    after = seated(pin(exam(), (student, "A", "3D")))
    assert ("A", "3D") not in before.values()
    assert after[student] == ("A", "3D") and moved(before, after) == {student}


def test_an_occupied_seat_is_swapped_even_across_rooms() -> None:
    before = seated(exam())
    student, other = in_room(before, "A")[0], in_room(before, "B")[-1]
    after = seated(pin(exam(), (student, *before[other])))
    assert (after[student], after[other]) == (before[other], before[student])
    assert moved(before, after) == {student, other}


def test_a_free_seat_in_another_room_trades_with_the_student_farthest_back() -> None:
    before = seated(exam())
    student, partner = in_room(before, "A")[0], in_room(before, "B")[-1]
    after = seated(pin(exam(), (student, "B", "3D")))
    assert after[student] == ("B", "3D") and after[partner] == before[student]
    assert moved(before, after) == {student, partner}


def test_two_pins_exchange_two_students_and_survive_a_new_seed() -> None:
    before = seated(exam())
    first, second = in_room(before, "A")[2], in_room(before, "B")[1]
    cfg = pin(exam(), (first, *before[second]), (second, *before[first]))
    assert moved(before, seated(cfg)) == {first, second}
    reshuffled = seated(replace(cfg, seed="another"))
    assert reshuffled[first] == before[second] and reshuffled[second] == before[first]
    assert len(moved(before, reshuffled)) > 6


def test_impossible_pins_are_explained() -> None:
    before = seated(exam())
    student = in_room(before, "A")[0]
    with pytest.raises(ValueError, match="Pinned student unknown is not taking this exam"):
        seated(pin(exam(), ("unknown", "A", "1A")))
    with pytest.raises(
        ValueError,
        match=r"Empty has no student who could trade places with Surname\d+, Student\d+ \(",
    ):
        seated(pin(exam(), (student, "Empty", "1A")))
    rooms = [Room("A", 3, 4, 7), Room("B", 3, 4, 5)]
    cfg = replace(config(rooms), section_policy="separate_rooms")
    with pytest.raises(ValueError, match="another section uses that room"):
        allocate(pin(cfg, ("1-000", "B", "1A")), section_students(7, 5))


def test_published_seats_and_pins_work_together() -> None:
    cfg, students = exam(), people(12)
    before = assign(cfg, students)
    old = places(before)
    student = in_room(old, "A")[0]
    saved = saved_text(cfg, before)
    # Counts follow the published seats, so a free seat costs nobody else a move.
    for target in (("B", "3D"), ("Empty", "2B")):
        result = allocate(pin(cfg, (student, *target)), students, saved, keep_strictly=False)
        assert moved(old, places(result.assignments)) == {student}
        assert result.changes is not None
        assert result.changes.rooms == {"A", target[0]}
        assert sum(room.student_count for room in result.config.rooms) == 12
    # A plain reprint keeps the configured counts and therefore trades places.
    strict = allocate(pin(cfg, (student, "B", "3D")), students, saved)
    assert len(moved(old, places(strict.assignments))) == 2
    assert strict.config.rooms == cfg.rooms


@pytest.mark.parametrize(
    ("pins", "message"),
    [
        ("00000001", "list of tables"),
        (["00000001"], "list of tables"),
        ([{"student_id": "1", "room": "A"}], "needs a student_id, a room, and a seat"),
        ([{"student_id": 1, "room": "A", "seat": "1A"}], "needs a student_id"),
        ([{"student_id": "1", "room": "A", "seat": "1A", "note": "x"}], "Unknown pinned seat"),
        ([{"student_id": "1", "room": "Z", "seat": "1A"}], "unknown room: Z"),
        ([{"student_id": "1", "room": "A", "seat": "9A"}], "blocked or outside the grid"),
        ([{"student_id": "1", "room": "A", "seat": "3D"}], "blocked or outside the grid"),
        (
            [
                {"student_id": "1", "room": "A", "seat": "1A"},
                {"student_id": "1", "room": "B", "seat": "1A"},
            ],
            "only one seat",
        ),
        (
            [
                {"student_id": "1", "room": "A", "seat": "1A"},
                {"student_id": "2", "room": "A", "seat": "1A"},
            ],
            "pinned to the same seat",
        ),
    ],
)
def test_invalid_pins(pins: Any, message: str) -> None:
    raw = {**settings(), "pinned_seats": pins}
    raw["rooms"][0]["blocked_seats"] = ["3D"]
    with pytest.raises(ValueError, match=message):
        config_from_dict(raw)


def test_new_settings_survive_saving_and_loading() -> None:
    cfg = replace(
        pin(exam(), ("00000001", "A", "3D"), ("00000002", "B", "1A")), posted_ids="masked"
    )
    compact = compact_config(config_to_dict(cfg, {}))
    assert parse_config(config_to_toml(compact), "exam.toml")[0] == cfg
    assert parse_config(json.dumps(compact), "exam.json")[0] == cfg
    assert "pinned_seats" not in config_to_dict(exam(), {})
    with pytest.raises(ValueError, match="posted_ids must be full or masked"):
        config_from_dict({**settings(), "posted_ids": "hidden"})
