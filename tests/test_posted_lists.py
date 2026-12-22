"""Door lists, the room finder, and seating plans: what is shown, and on how many sheets."""

import csv
import io
from dataclasses import replace
from pathlib import Path
from zipfile import ZipFile

import pytest
from pypdf import PdfReader

from exam_seating_generator.allocation import assign
from exam_seating_generator.models import Config, Room, Student
from exam_seating_generator.package import build
from exam_seating_generator.pdf.drawing import register_fonts
from exam_seating_generator.pdf.lists import posted_ids
from exam_seating_generator.pdf.preflight import check_printable
from exam_seating_generator.pdf.seating_plan import plan_layout
from exam_seating_generator.roster import sort_key
from tests.test_generator import config, people, roster_csv


def page_texts(path: Path) -> list[str]:
    return [" ".join(page.extract_text().split()) for page in PdfReader(path).pages]


def generate(tmp_path: Path, cfg: Config, students: list[Student]) -> Path:
    roster_csv(tmp_path / "roster.csv", students)
    build(cfg, {}, tmp_path / "roster.csv", tmp_path / "exam")
    return tmp_path / "exam"


def test_masked_ids_stay_recognizable() -> None:
    cfg = replace(config([Room("A", 1, 1, 1)]), posted_ids="masked")
    students = [
        Student("22201234", "Ayşe", "Yılmaz"),
        Student("22301234", "Ayşe", "Yılmaz"),  # Same name and the same last five digits.
        Student("22409999", "Can", "Öztürk"),
        Student("A-17", "Ece", "Kaya"),
        Student("7", "Efe", "Kaya"),
    ]
    assert posted_ids(cfg, students) == {
        "22201234": "**201234",
        "22301234": "**301234",
        "22409999": "****9999",
        "A-17": "**17",
        "7": "*",
    }
    assert posted_ids(config([Room("A", 1, 1, 1)]), students)["7"] == "7"


def test_posted_lists_hide_ids_that_proctors_still_see(tmp_path: Path) -> None:
    cfg = replace(config([Room("A", 3, 4, 7), Room("B", 3, 4, 5)]), posted_ids="masked")
    students = [replace(s, student_id=f"2220{i:04}") for i, s in enumerate(people(12))]
    output = generate(tmp_path, cfg, students)
    doors = " ".join(page_texts(output / "EEE212_Door_Lists.pdf"))
    finder = " ".join(page_texts(output / "EEE212_Room_Finder.pdf"))
    plans = " ".join(page_texts(output / "EEE212_Seating_Plans.pdf"))
    for student in students:
        for posted in (doors, finder):
            assert student.student_id not in posted
            assert f"****{student.student_id[-4:]}" in posted
        assert student.student_id in plans


def test_room_finder_lists_everyone_by_surname_with_their_room(tmp_path: Path) -> None:
    cfg = config([Room("EE03", 7, 6, 40), Room("Büyük Amfi 2", 7, 6, 41), Room("Spare", 2, 2, 0)])
    students = people(81)
    output = generate(tmp_path, cfg, students)
    pages = page_texts(output / "EEE212_Room_Finder.pdf")
    text = " ".join(pages)
    assert len(pages) == 2 and "Page 2 of 2" in pages[1]
    assert "Find your room: Ö - S" in pages[0] and "Find your room: S " in pages[1]
    seats = sorted(assign(cfg, students), key=lambda a: sort_key(a.student))
    entries = [
        f"{a.student.surname} {a.student.given_name} {a.student.student_id} {a.room} {a.seat}"
        for a in seats
    ]
    positions = [text.index(entry) for entry in entries]
    assert positions == sorted(positions)
    with ZipFile(output / "EEE212_Exam_Package.zip") as archive:
        assert "EEE212_Room_Finder.pdf" in archive.namelist()


def test_one_room_needs_no_room_finder(tmp_path: Path) -> None:
    output = generate(tmp_path, config([Room("A", 2, 2, 3), Room("Spare", 2, 2, 0)]), people(3))
    assert not (output / "EEE212_Room_Finder.pdf").exists()


@pytest.mark.parametrize(("count", "sheets"), [(27, 1), (33, 1), (42, 1), (43, 2), (84, 2)])
def test_door_lists_tighten_before_they_need_another_sheet(count: int, sheets: int) -> None:
    room = Room("Hall", 12, 7, count)
    cfg = config([room])
    assert check_printable(cfg, assign(cfg, people(count))).door_pages == {"Hall": sheets}


@pytest.mark.parametrize(
    ("rows", "columns", "aisles", "paper"),
    [
        (8, 6, (2, 4), "A4"),
        (7, 8, (4,), "A4"),
        (10, 8, (4,), "A3"),
        (17, 14, (4, 10), "A2"),
    ],
)
def test_seating_plans_use_the_smallest_readable_paper(
    rows: int, columns: int, aisles: tuple[int, ...], paper: str
) -> None:
    room = Room("Hall", rows, columns, rows * columns, aisles)
    cfg = config([room])
    assert check_printable(cfg, assign(cfg, people(rows * columns))).papers == {"Hall": paper}


def test_long_names_move_to_larger_paper_instead_of_shrinking() -> None:
    register_fonts()
    cfg = config([Room("Hall", 8, 6, 1, (2, 4))])
    long_name = Student("00000001", "Abdurrahman Muhammed", "Karaosmanoğulları")
    seats = assign(cfg, [long_name])
    assert plan_layout(cfg.rooms[0], seats).paper == "A3"
    with pytest.raises(ValueError, match="rows are too close.*set paper_size to 'auto'"):
        plan_layout(replace(cfg.rooms[0], paper_size="A4"), seats)


def test_seating_plan_names_free_seats_and_leaves_blocked_ones_out(tmp_path: Path) -> None:
    cfg = config([Room("A", 2, 4, 3, (2,), ("1A", "2D"))])
    text = page_texts(generate(tmp_path, cfg, people(3)) / "EEE212_Seating_Plans.pdf")[0]
    taken = {a.seat for a in assign(cfg, people(3))}
    for seat in {"1B", "1C", "1D", "2A", "2B", "2C"} - taken:
        assert f" {seat} " in text
    assert "1A" not in text and "2D" not in text
    assert "Hatched places are not in use." in text


@pytest.mark.parametrize(
    ("setting", "value", "message"),
    [
        ("course", "数学 101", "course name '数学 101' contains characters .* 学 数"),
        ("exam_title", "Exam 🎓", "exam title .* cannot print: 🎓"),
        ("exam_title", "A" * 90, "too long to print beside"),
    ],
)
def test_titles_that_cannot_be_printed_are_refused(setting: str, value: str, message: str) -> None:
    cfg = config([Room("A", 2, 2, 2)])
    cfg = replace(cfg, course=value) if setting == "course" else replace(cfg, exam_title=value)
    with pytest.raises(ValueError, match=message):
        check_printable(cfg, assign(cfg, people(2)))


def test_names_and_rooms_that_cannot_be_printed_are_refused() -> None:
    cfg = config([Room("A", 2, 2, 1)])
    with pytest.raises(ValueError, match="The name '山田 太郎' contains"):
        check_printable(cfg, assign(cfg, [Student("1", "山田", "太郎")]))
    cfg = config([Room("教室", 2, 2, 1)])
    with pytest.raises(ValueError, match="The room name '教室' contains"):
        check_printable(cfg, assign(cfg, people(1)))


def test_long_titles_wrap_on_the_lists(tmp_path: Path) -> None:
    cfg = replace(
        config([Room("Conference Hall 2", 2, 3, 4), Room("A", 2, 2, 2)]),
        exam_title="Electronic Circuits Laboratory Second Midterm Examination",
    )
    output = generate(tmp_path, cfg, people(6))
    for name in ("Door_Lists", "Room_Finder", "Seating_Plans"):
        for text in page_texts(output / f"EEE212_{name}.pdf"):
            assert "EEE 212 - Electronic Circuits Laboratory Second Midterm Examination" in text


def test_saved_csv_opens_with_turkish_letters_in_excel(tmp_path: Path) -> None:
    output = generate(tmp_path, config([Room("A", 2, 2, 3)]), people(3))
    data = (output / "EEE212_Assignments.csv").read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    assert (
        rows[0]["surname"] == "Öztürk" and rows[0]["seat"] == rows[0]["row"] + rows[0]["position"]
    )
