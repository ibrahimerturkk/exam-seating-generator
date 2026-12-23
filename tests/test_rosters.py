"""Protect student identity, CSV interoperability, and saved allocation checks."""

import csv
import io
from dataclasses import replace
from pathlib import Path

import pytest

from exam_seating_generator.allocation import assign, validate_assignments
from exam_seating_generator.models import Room, Student
from exam_seating_generator.roster import (
    load_roster,
    parse_roster,
    read_roster,
    sample_students,
    sort_key,
)
from tests.test_generator import config, people, reprint, saved_text


@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
def test_alias_headers_delimiters_and_optional_sections(tmp_path: Path, delimiter: str) -> None:
    path = tmp_path / "roster.csv"
    path.write_text(
        delimiter.join(["Student No", "First Name", "Last Name"])
        + "\n"
        + delimiter.join(["00123", "C\u0327ag\u0306rı", "O\u0308ztu\u0308rk"])
        + "\n",
        encoding="utf-8-sig",
    )
    assert read_roster(path) == [Student("00123", "Çağrı", "Öztürk")]


@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
def test_padded_fields_blank_lines_and_trailing_tabs_are_ignored(delimiter: str) -> None:
    stream = io.StringIO()
    writer = csv.writer(stream, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow([" student_id ", " given_name ", " surname ", " section "])
    writer.writerow([" 00123 ", " Çağrı İhsan ", " Öztürk, Kaya ", " 1 "])
    padded = " \t\r\n" + " \t\r\n".join(stream.getvalue().split("\r\n")) + " \t\r\n"
    assert parse_roster(padded) == [Student("00123", "Çağrı İhsan", "Öztürk, Kaya", "1")]


@pytest.mark.parametrize("padding", ["   ", "\t\t", " \t \u00a0 "])
def test_section_list_trailing_whitespace_preserves_students(padding: str) -> None:
    rows = [
        "Section: 1",
        "1\tÖztürk\tÇağrı İhsan\t00000001",
        "",
        "Section: 2",
        "1\tGüz\tİpek Tuna\t00000002",
    ]
    content = "\ufeff" + "\r\n".join(row + padding for row in rows)
    assert parse_roster(content) == [
        Student("00000001", "Çağrı İhsan", "Öztürk", "1"),
        Student("00000002", "İpek Tuna", "Güz", "2"),
    ]


def test_whitespace_handling_preserves_multiline_quoted_fields_and_empty_section() -> None:
    content = 'student_id,given_name,surname,section\n00123,"Çağrı\nİhsan",Öztürk, \t\n \t\n'
    assert parse_roster(content) == [Student("00123", "Çağrı İhsan", "Öztürk")]
    tsv = "student_id\tgiven_name\tsurname\tsection\t \t\n00123\tÇağrı\tÖztürk\t\t \t\n"
    assert parse_roster(tsv) == [Student("00123", "Çağrı", "Öztürk")]


@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
def test_padded_csv_preserves_escaped_quotes_and_multiline_names(delimiter: str) -> None:
    stream = io.StringIO()
    writer = csv.writer(stream, delimiter=delimiter)
    writer.writerow(["student_id", "given_name", "surname", "section"])
    writer.writerow(["00123", ' Çağrı "Example"\nİhsan ', " Öztürk, Kaya ", ""])
    assert parse_roster(" \t\n" + stream.getvalue() + " \t\n") == [
        Student("00123", 'Çağrı "Example" İhsan', "Öztürk, Kaya")
    ]


@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
def test_whitespace_does_not_hide_missing_fields_or_extra_data(delimiter: str) -> None:
    header = delimiter.join(["student_id", "given_name", "surname", "section"])
    for values in (["001", "Name"], ["001", "Name", "Surname", "1", "extra"]):
        content = f"{header}\n \t\n{delimiter.join(values)} \t\n"
        with pytest.raises(ValueError, match="wrong number of columns"):
            parse_roster(content)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("student_id,given_name,surname\n", "lists no students"),
        ("id,given_name,surname\n001,A,B,extra", "number of columns"),
        ("id,given_name,surname\n001,A", "number of columns"),
        ("id,student_id,given_name,surname\n001,001,A,B", "more than one student_id column"),
        ("id,given_name\n001,A", "needs headers"),
        ("id,given_name,surname\n../001,A,B", "may contain only letters"),
        ("id,given_name,surname\n001,,B", "needs a given name and a surname"),
        ("Section: 1\nnot a student", "expected a number, surname"),
    ],
)
def test_malformed_rosters(tmp_path: Path, content: str, message: str) -> None:
    path = tmp_path / "roster.csv"
    path.write_text(content)
    with pytest.raises(ValueError, match=message):
        read_roster(path)


TURKISH_TABLE = "Sıra No;Öğrenci No;Adı;Soyadı;Şube;E-posta;;\r\n1;00123;Işıl;Doğan;2;x@y.z;;\r\n"


@pytest.mark.parametrize(
    ("codec", "encoding"),
    [
        ("utf-8", "UTF-8"),
        ("utf-8-sig", "UTF-8"),
        ("utf-16", "UTF-16"),
        ("cp1254", "Windows-1254"),
    ],
)
def test_excel_encodings_and_turkish_headers(codec: str, encoding: str) -> None:
    loaded = load_roster(TURKISH_TABLE.encode(codec), "liste.csv")
    assert loaded.students == [Student("00123", "Işıl", "Doğan", "2")]
    assert loaded.encoding == encoding
    assert bool(loaded.notes) == (encoding != "UTF-8")


def test_mac_excel_files_are_not_mistaken_for_windows_files() -> None:
    content = "Öğrenci No;Ad;Soyad\n1;Gülçin;Özgür\n2;İpek;Güneş\n"
    loaded = load_roster(content.encode("mac_turkish"))
    assert loaded.encoding == "Mac Turkish"
    assert [s.full_name for s in loaded.students] == ["Gülçin Özgür", "İpek Güneş"]


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"PK\x03\x04...", "Excel workbook"),
        (b"\xd0\xcf\x11\xe0...", "Excel workbook"),
        (b"id\0,given_name,surname", "Cannot read the letters"),
        ("id,given_name,surname\n1,A,Do\ufffdan".encode(), "damaged before"),
        ("id,given_name,surname\n1,A,DoÄŸan".encode(), "probably 'A Doğan'"),
    ],
)
def test_unreadable_or_damaged_files_are_refused(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        load_roster(data)


def test_lost_letters_are_pointed_out() -> None:
    loaded = load_roster(b"id,given_name,surname\n1,Ali,Do?an\n2,Ay_e,Kaya\n")
    assert loaded.notes == [
        "Letters may have been lost when the file was saved: Do?an, Ali; Kaya, Ay_e."
    ]


def test_full_name_columns_are_explained_instead_of_guessed() -> None:
    with pytest.raises(ValueError, match=r"one column \(Adı Soyadı\)"):
        parse_roster("Öğrenci No,Adı Soyadı\n1,Ali Kaya\n")


def test_section_lists_split_compound_surnames_on_wide_gaps_and_note_guesses() -> None:
    content = (
        "ŞUBE: 1\n1\tÖrnek Baş\tCan  Deniz\t1\n2\tÖrnek Baş    Can Deniz\t2\n"
        "3 Kaya Ali 3\n4 Örnek Baş Can 4\n"
    )
    loaded = load_roster(content.encode())
    assert loaded.kind == "section_list"
    assert loaded.students[0] == Student("1", "Can Deniz", "Örnek Baş", "1")
    assert loaded.students[1] == Student("2", "Can Deniz", "Örnek Baş", "1")
    assert loaded.students[2] == Student("3", "Ali", "Kaya", "1")
    assert len(loaded.notes) == 1 and loaded.notes[0].endswith("gap: Örnek, Baş Can.")


def test_names_to_confirm_prefer_accented_letters() -> None:
    names = ["Ali Kaya", "Çağrı İhsan Öztürk", "Can Er", "Gül Işık", "Eda Al"]
    students = [Student(str(i), *name.rsplit(" ", 1)) for i, name in enumerate(names)]
    assert [s.full_name for s in sample_students(students, 2)] == [names[1], names[3]]


def test_turkish_surname_order_and_identity_tiebreak() -> None:
    surnames = ["Z", "Ü", "U", "Ş", "S", "Ö", "O", "İ", "I", "Ğ", "G", "Ç", "C"]
    students = [Student(str(i), "Name", name) for i, name in enumerate(surnames)]
    assert [s.surname for s in sorted(students, key=sort_key)] == list(reversed(surnames))
    assert sort_key(Student("01", "A", "B"), "unicode") < sort_key(
        Student("02", "A", "B"), "unicode"
    )


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("duplicate-student", "more than one"),
        ("missing-student", "cover the roster"),
        ("unknown-room", "Unavailable seat"),
        ("blocked-seat", "Unavailable seat"),
        ("wrong-room-count", "expected"),
    ],
)
def test_assignment_validation_rejects_invalid_allocations(case: str, message: str) -> None:
    cfg = config([Room("A", 2, 2, 2, blocked_seats=("2B",)), Room("B", 2, 2, 1)])
    students = people(3)
    assignments = assign(cfg, students)
    if case == "duplicate-student":
        assignments.append(assignments[0])
    elif case == "missing-student":
        assignments.pop()
    elif case == "unknown-room":
        assignments[0] = replace(assignments[0], room="Unknown")
    elif case == "blocked-seat":
        assignments[0] = replace(assignments[0], room="A", seat="2B")
    else:
        assignments[0] = replace(assignments[0], room="B", seat="2A")
        assignments[-1] = replace(assignments[-1], room="B", seat="1A")
    with pytest.raises(ValueError, match=message):
        validate_assignments(cfg, students, assignments)


@pytest.mark.parametrize(
    ("saved", "message"),
    [
        ("student_id,room\n001,A\n", "no student_id, room, and seat columns"),
        ("student_id,room,seat\nunknown,A,1A\n", "unknown/excluded"),
        ("student_id,room,seat\n00000001,A,1A\n", "cover the roster"),
    ],
)
def test_saved_csv_requires_headers_and_known_students(saved: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        reprint(config([Room("A", 2, 2, 2)]), people(2), saved)


def test_saved_csv_survives_a_round_trip_through_a_spreadsheet() -> None:
    cfg = config([Room("A", 2, 2, 3)])
    students = people(3)
    result = assign(cfg, students)
    saved = "student_id,room,seat\n" + "".join(
        f"{a.student.student_id.lstrip('0')},{a.room},{a.seat.lower()}\n" for a in result
    )
    assert set(reprint(cfg, students, saved)) == set(result)
    twins = [Student("007", "A", "B"), Student("07", "C", "D")]
    with pytest.raises(ValueError, match="unknown/excluded student: 7"):
        reprint(config([Room("A", 1, 2, 2)]), twins, "id,room,seat\n7,A,1A\n")


def test_saved_csv_section_changes_require_resolution() -> None:
    cfg = config([Room("A", 2, 2, 2)])
    students = people(2)
    saved = saved_text(cfg, assign(cfg, students))
    with pytest.raises(ValueError, match="section does not match"):
        reprint(cfg, [replace(students[0], section="2"), students[1]], saved)


def test_examples_hold_only_made_up_students() -> None:
    """Every made-up ID starts with 0000 or 9000, so that a real class list stands out."""
    for path in (Path(__file__).parents[1] / "examples").glob("*.csv"):
        # A count, because a failing test must not print the names it found.
        real = sum(not s.student_id.startswith(("0000", "9000")) for s in read_roster(path))
        assert real == 0, f"{path.name} may list real students. Keep those files in private/."
