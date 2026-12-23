"""Seats that students already know must survive changes to the roster and the rooms."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from exam_seating_generator.allocation import Allocation, allocate, assign
from exam_seating_generator.cli import main
from exam_seating_generator.config import config_to_dict, config_to_toml
from exam_seating_generator.models import Assignment, Config, Room, Student
from exam_seating_generator.package import build
from exam_seating_generator.published import parse_published
from tests.test_generator import config, people, roster_csv, saved_text
from tests.test_sections import section_students


def update(cfg: Config, students: list[Student], saved: str) -> Allocation:
    return allocate(cfg, students, saved, keep_strictly=False)


def places(assignments: list[Assignment]) -> dict[str, tuple[str, str]]:
    return {a.student.student_id: a.place for a in assignments}


@pytest.mark.parametrize("policy", ["front_first", "spread", "gaps", "random"])
def test_a_late_student_and_a_withdrawal_move_nobody_else(policy: str) -> None:
    rooms = [Room(name, 7, 6, 27, (2, 4), (), policy) for name in ("EE03", "EE04", "EE05")]
    cfg = config(rooms)
    students = people(84)
    before = assign(cfg, students[:81])
    now = [*students[1:81], students[83]]
    result = update(cfg, now, saved_text(cfg, before))
    again = update(cfg, list(reversed(now)), saved_text(cfg, before))
    assert places(result.assignments) == places(again.assignments)
    assert result.changes is not None
    assert result.changes.kept == 80
    assert [a.student for a in result.changes.added] == [students[83]]
    assert [a.student.student_id for a in result.changes.removed] == [students[0].student_id]
    assert result.changes.moved == result.changes.renamed == []
    old, new = places(before), places(result.assignments)
    assert all(new[s.student_id] == old[s.student_id] for s in students[1:81])
    assert result.changes.rooms == {old[students[0].student_id][0], new[students[83].student_id][0]}
    # The planned counts cannot fit a changed roster, so they follow from the seats.
    assert sum(room.student_count for room in result.config.rooms) == 81


def test_only_students_who_lost_their_seat_move() -> None:
    cfg = config([Room("A", 3, 4, 8), Room("B", 3, 4, 4), Room("C", 2, 2, 2)])
    students = people(14)
    before = assign(cfg, students)
    old = places(before)
    lost_seat = next(a for a in before if a.room == "A")
    changed = replace(
        cfg, rooms=(replace(cfg.rooms[0], blocked_seats=(lost_seat.seat,)), cfg.rooms[1])
    )
    result = update(changed, students, saved_text(cfg, before))
    assert result.changes is not None
    moved = {new.student.student_id for _, new in result.changes.moved}
    assert moved == {lost_seat.student.student_id, *(i for i in old if old[i][0] == "C")}
    report = result.changes.report(result.config)
    assert report["kept"] == 11 and len(report["moved"]) == 3
    assert {"A", "C"} <= set(report["rooms_to_reprint"])
    assert all(item["from_room"] in "AC" for item in report["moved"])


def test_corrected_names_keep_their_seat_and_are_reported() -> None:
    cfg = config([Room("A", 2, 2, 3)])
    students = people(3)
    saved = saved_text(cfg, assign(cfg, students))
    corrected = [students[0], replace(students[1], surname="Doğan"), students[2]]
    result = update(cfg, corrected, saved)
    assert result.changes is not None and result.changes.kept == 3
    report = result.changes.report(cfg)
    assert report["renamed"] == [
        {
            "student_id": "00000002",
            "name": "Doğan, Student2",
            "from_name": "Surname2, Student2",
            **dict(zip(("room", "seat"), places(result.assignments)["00000002"], strict=True)),
        }
    ]
    assert report["rooms_to_reprint"] == ["A"]
    # A reprint promises the same sheets, so it refuses instead.
    with pytest.raises(ValueError, match="surname does not match the roster for 00000002"):
        allocate(cfg, corrected, saved)


def test_saved_files_that_went_through_a_spreadsheet_still_match() -> None:
    cfg = config([Room("A", 2, 2, 3)])
    students = people(3)
    before = places(assign(cfg, students))
    rows = "".join(f"{i.lstrip('0')};{room};{seat.lower()}\n" for i, (room, seat) in before.items())
    result = update(cfg, students, f"student_id;room;seat\n{rows}")
    assert places(result.assignments) == before
    assert result.changes is not None and result.changes.renamed == []
    removed = update(cfg, students[:2], f"student_id;room;seat\n{rows}").changes
    assert removed is not None
    assert removed.report(cfg)["removed"][0]["name"] == ""


def test_an_empty_room_opens_only_when_the_others_are_full() -> None:
    cfg = config([Room("A", 2, 2, 3), Room("Spare", 4, 4, 0)])
    students = people(6)
    saved = saved_text(cfg, assign(cfg, students[:3]))
    one = update(cfg, students[:4], saved)
    assert [room.student_count for room in one.config.rooms] == [4, 0]
    two = update(cfg, students[:6], saved)
    assert [room.student_count for room in two.config.rooms] == [4, 2]


def test_no_free_seat_and_wrong_files_are_explained() -> None:
    cfg = config([Room("A", 2, 2, 4)])
    students = people(5)
    saved = saved_text(cfg, assign(cfg, students[:4]))
    with pytest.raises(ValueError, match=r"no free seat for Student5 Surname5 \(00000005\)"):
        update(cfg, students, saved)
    strangers = [replace(s, student_id=f"9{s.student_id}") for s in students[1:4]]
    with pytest.raises(ValueError, match="Only 1 of 4 published seats belong to this student list"):
        update(cfg, [students[0], *strangers], saved)
    with pytest.raises(ValueError, match="Only 0 of 0"):
        update(cfg, students[:4], "student_id,room,seat\n")


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ("00000001,A,1A\n00000001,A,1B\n", "a student has more than one assignment"),
        ("00000001,A,1A\n00000002,A,1a\n", "two students share the same room and seat"),
    ],
)
def test_contradictory_saved_files_are_refused(rows: str, message: str) -> None:
    with pytest.raises(ValueError, match=f"seats.csv: {message}"):
        parse_published(f"student_id,room,seat\n{rows}", "seats.csv")


@pytest.mark.parametrize("policy", ["separate_rooms", "keep_together"])
def test_late_students_follow_the_section_rule(policy: str) -> None:
    rooms = [Room("A", 3, 4, 7), Room("B", 3, 4, 5), Room("C", 3, 4, 0)]
    cfg = replace(config(rooms), section_policy=policy)
    students = section_students(7, 5)
    before = assign(cfg, students)
    home = {a.student.section: a.room for a in before}
    late = [
        Student("1-late", "Late", "One", "1"),
        Student("2-late", "Late", "Two", "2"),
        Student("3-late", "Late", "Three", "3"),
    ]
    result = update(cfg, students + late, saved_text(cfg, before))
    assert result.changes is not None
    assert result.changes.kept == 12 and not result.changes.moved
    assert {a.student.section: a.room for a in result.changes.added} == {**home, "3": "C"}

    full = [Student(f"1-x{i}", "Late", f"Name{i}", "1") for i in range(6)]
    if policy == "separate_rooms":  # The section may continue in the empty room.
        extended = update(cfg, students + full, saved_text(cfg, before))
        assert [room.student_count for room in extended.config.rooms][2] == 1
    else:
        with pytest.raises(ValueError, match="no free seat for .* in a room for section 1"):
            update(cfg, students + full, saved_text(cfg, before))


@pytest.mark.parametrize("policy", ["separate_rooms", "keep_together"])
def test_a_student_who_changes_section_moves_to_its_room(policy: str) -> None:
    cfg = replace(config([Room("A", 3, 4, 7), Room("B", 3, 4, 5)]), section_policy=policy)
    students = section_students(7, 5)
    before = assign(cfg, students)
    home = {a.student.section: a.room for a in before}
    now = [replace(students[0], section="2"), *students[1:]]
    result = update(cfg, now, saved_text(cfg, before))
    assert result.changes is not None
    assert result.changes.kept == 11
    assert [(old.room, new.room) for old, new in result.changes.moved] == [(home["1"], home["2"])]


def test_switching_a_published_mixed_plan_to_separate_sections() -> None:
    students = section_students(10, 2)
    cfg = config([Room("A", 3, 4, 6), Room("B", 3, 4, 6)])
    separate = replace(cfg, section_policy="separate_rooms")
    saved = saved_text(cfg, assign(cfg, students))
    # Section 1 has the majority in both rooms, so section 2 has nowhere to go.
    with pytest.raises(ValueError, match="room for section 2. Add a room, .* make a new plan"):
        update(separate, students, saved)
    spare = replace(separate, rooms=(*cfg.rooms, Room("C", 3, 4, 0)))
    result = update(spare, students, saved)
    assert result.changes is not None and result.changes.kept == 10
    assert [room.student_count for room in result.config.rooms][2] == 2


def test_an_update_is_reported_in_the_package(tmp_path: Path) -> None:
    cfg = config([Room("A", 3, 3, 4), Room("B", 3, 3, 4)])
    students = people(9)
    roster, saved = tmp_path / "roster.csv", tmp_path / "published.csv"
    roster_csv(roster, students)
    saved.write_text(saved_text(cfg, assign(cfg, students[:8])), encoding="utf-8")
    with pytest.raises(ValueError, match="sum to 8.\nIf the student list .* --update-assignments"):
        build(cfg, {}, roster, tmp_path / "exam", saved)
    with pytest.raises(
        ValueError, match="^roster.csv has no student_id, room, and seat .*package.$"
    ):
        build(cfg, {}, roster, tmp_path / "exam", roster)
    report = build(cfg, {}, roster, tmp_path / "exam", saved, update=True)
    assert report["published_seats"]["kept"] == 8
    assert report["published_seats"]["added"][0]["student_id"] == "00000009"
    manifest = json.loads((tmp_path / "exam/manifest.json").read_text(encoding="utf-8"))
    assert manifest["reused_assignments"] is True
    assert sum(room["student_count"] for room in manifest["config"]["rooms"]) == 9
    # The new CSV is what students are told now, so the next update starts from it.
    again = build(
        cfg, {}, roster, tmp_path / "next", tmp_path / "exam/EEE212_Assignments.csv", update=True
    )
    assert again["published_seats"]["kept"] == 9
    assert again["published_seats"]["rooms_to_reprint"] == []


def test_cli_update_lists_every_change(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cfg = config([Room("A", 3, 3, 4), Room("B", 3, 3, 4)])
    students = people(9)
    now = [replace(students[1], surname="Doğan"), *students[2:9]]
    roster_csv(tmp_path / "roster.csv", now)
    # Student 3 sat in the seat that is blocked now.
    before = assign(cfg, students[:8])
    seat = next(a for a in before if a.student == students[2])
    rooms = tuple(
        replace(r, blocked_seats=(seat.seat,)) if r.name == seat.room else r for r in cfg.rooms
    )
    (tmp_path / "published.csv").write_text(saved_text(cfg, before), encoding="utf-8")
    settings = config_to_dict(replace(cfg, rooms=rooms), {"roster_file": "roster.csv"})
    (tmp_path / "exam.toml").write_text(config_to_toml(settings), encoding="utf-8")
    arguments = ["--config", str(tmp_path / "exam.toml"), "--output", str(tmp_path / "exam")]
    assert main([*arguments, "--update-assignments", str(tmp_path / "published.csv")]) == 0
    output = capsys.readouterr().out
    assert "Published seats: 6 kept, 1 added, 1 moved, 1 removed." in output
    assert "Added: Surname9, Student9 (00000009) -> " in output
    assert f"Moved: Surname3, Student3 (00000003) from {seat.room} {seat.seat} to " in output
    assert "Removed: Öztürk, Çağrı İhsan (00000001) from " in output
    assert "Renamed: Surname2, Student2 is now Doğan, Student2 (00000002)" in output
    assert "Print again: A" in output


def test_cli_update_suggests_the_new_room_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = config([Room("A", 3, 3, 4)])
    roster_csv(tmp_path / "roster.csv", people(5))
    (tmp_path / "published.csv").write_text(
        saved_text(cfg, assign(cfg, people(4))), encoding="utf-8"
    )
    settings = config_to_dict(cfg, {"roster_file": "roster.csv"})
    (tmp_path / "exam.json").write_text(json.dumps(settings), encoding="utf-8")
    arguments = ["--config", str(tmp_path / "exam.json"), "--output", str(tmp_path / "exam")]
    main([*arguments, "--update-assignments", str(tmp_path / "published.csv")])
    assert "A: 5 (set student_count = 5 in your config)" in capsys.readouterr().out
