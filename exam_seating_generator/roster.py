"""Read student lists: ordinary tables and section-headed exports."""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from pathlib import Path

from .models import Student
from .text import clean, decode_text, misread, to_ascii

# Headers are compared without case, accents, spaces, or punctuation.
COLUMNS = {
    "student_id": (
        "id",
        "studentid",
        "studentno",
        "studentnumber",
        "ogrenciid",
        "ogrencino",
        "ogrencinumarasi",
        "ogrno",
        "numara",
        "okulno",
    ),
    "given_name": ("givenname", "firstname", "name", "ad", "adi", "isim", "ismi"),
    "surname": ("surname", "lastname", "familyname", "soyad", "soyadi", "soyisim"),
    "section": ("section", "sube", "subeno"),
    "room": ("room",),
    "seat": ("seat", "seatcode"),
}
HEADER_KEYS = {header: column for column, headers in COLUMNS.items() for header in headers}
FULL_NAME_HEADERS = {
    "adsoyad",
    "adisoyadi",
    "adivesoyadi",
    "advesoyad",
    "soyadad",
    "soyadiadi",
    "isimsoyisim",
    "namesurname",
    "fullname",
    "studentname",
}
SECTION_HEADING = re.compile(r"\s*(?:section|şube)\s*:\s*(\S+)\s*", re.IGNORECASE)


@dataclass(frozen=True)
class Roster:
    students: list[Student]
    content: str
    encoding: str
    kind: str
    notes: list[str]  # Things a person should look at before trusting the names.


def simplified(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", to_ascii(header).lower())


def header_key(header: str) -> str:
    key = simplified(header)
    return HEADER_KEYS.get(key, key)


def parse_csv(content: str, label: str) -> tuple[list[str], list[dict[str, str]]]:
    # Detect the delimiter from the header, so padding and irregular blank rows
    # cannot affect detection. Do not strip the actual stream: tabs can delimit
    # empty fields, and quoted values can contain newlines.
    first = next((line for line in content.splitlines() if line.strip()), "")
    try:
        delimiter = csv.Sniffer().sniff(first.rstrip(" \t"), delimiters=",;\t").delimiter
    except csv.Error:
        delimiter = ","
    # Header-only sniffing cannot infer escaped quotes in later data rows.
    # Use standard CSV quoting independently of the detected delimiter.
    reader = csv.reader(io.StringIO(content), delimiter=delimiter, skipinitialspace=True)
    headers: list[str] | None = None
    records = []
    for row in reader:
        if not any(value.strip() for value in row):
            continue
        # Spreadsheets pad rows with empty cells. Dropping them must not hide a
        # missing field or discard any nonempty cell.
        minimum = len(headers) if headers is not None else 0
        while len(row) > minimum and not row[-1].strip():
            row.pop()
        if headers is None:
            headers = [header_key(value) for value in row]
            named = [header for header in headers if header]
            if len(set(named)) != len(named):
                repeated = next(header for header in named if named.count(header) > 1)
                raise ValueError(f"{label} has more than one {repeated} column.")
            full_name = next((v for v in row if simplified(v) in FULL_NAME_HEADERS), None)
            if full_name is not None and "surname" not in headers:
                raise ValueError(
                    f"{label} keeps the whole name in one column ({clean(full_name)}). Split it "
                    "into a given name and a surname column, because lists are sorted by surname."
                )
            continue
        if len(row) != len(headers):
            raise ValueError(f"{label}, row {reader.line_num}: wrong number of columns.")
        records.append({key: clean(value) for key, value in zip(headers, row, strict=True)})
    return headers or [], records


def is_section_list(content: str) -> bool:
    first = next((line for line in content.splitlines() if line.strip()), "")
    return SECTION_HEADING.fullmatch(first) is not None


def parse_section_list(content: str, label: str) -> tuple[list[Student], list[Student]]:
    """Return every student, and those whose surname had to be guessed."""
    students, guessed, section = [], [], ""
    for index, line in enumerate(content.splitlines(), 1):
        if not line.strip():
            continue
        if match := SECTION_HEADING.fullmatch(line):
            section = match[1]
            continue
        words = line.split()
        if len(words) < 4 or not words[0].isdigit():
            raise ValueError(
                f"{label}, line {index}: expected a number, surname, given name, and student ID."
            )
        # Each row is a number, surname, given name, and ID separated by tabs, but
        # some exports put a wide gap or a single space where a tab should be.
        for separator in (r"\t", r"\t|\s{2,}"):
            fields = [v.strip() for v in re.split(separator, line) if v.strip()]
            if len(fields) == 4:
                break
        clear = len(fields) == 4
        if not clear:
            fields = [words[0], words[1], " ".join(words[2:-1]), words[-1]]
        student = Student(clean(fields[3]), clean(fields[2]), clean(fields[1]), section)
        students.append(student)
        if not clear and len(words) > 4:
            guessed.append(student)
    return students, guessed


def parse_table(content: str, label: str) -> list[Student]:
    headers, records = parse_csv(content, label)
    if not {"student_id", "given_name", "surname"} <= set(headers):
        raise ValueError(
            f"{label} needs headers student_id,given_name,surname (section is optional). "
            "Turkish headers such as Öğrenci No, Ad, Soyad, and Şube also work."
        )
    return [
        Student(r["student_id"], r["given_name"], r["surname"], r.get("section", ""))
        for r in records
    ]


def check_students(students: list[Student], label: str) -> None:
    if not students:
        raise ValueError(f"{label} lists no students.")
    seen = set()
    for student in students:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", student.student_id):
            raise ValueError(
                f"{label}: student ID {student.student_id!r} may contain only letters, numbers, "
                "dots, hyphens, and underscores."
            )
        if student.student_id in seen:
            raise ValueError(f"{label} lists student ID {student.student_id} more than once.")
        if not student.given_name or not student.surname:
            raise ValueError(
                f"{label}: student {student.student_id} needs a given name and a surname."
            )
        seen.add(student.student_id)
        name = student.full_name
        intended = misread(name)
        if "\ufffd" in name or intended is not None:
            hint = f"; it was probably {intended!r}" if intended else ""
            raise ValueError(
                f"{label}: the name {name!r} was damaged before it was loaded{hint}. "
                "Export the list again and save it as 'CSV UTF-8'."
            )


def parse_students(content: str, label: str) -> tuple[list[Student], list[Student], str]:
    content = content.lstrip("\ufeff")
    guessed: list[Student] = []
    if is_section_list(content):
        kind = "section_list"
        students, guessed = parse_section_list(content, label)
    else:
        kind = "table"
        students = parse_table(content, label)
    check_students(students, label)
    return students, guessed, kind


def parse_roster(content: str, label: str = "roster.csv") -> list[Student]:
    return parse_students(content, label)[0]


def listed(students: list[Student], limit: int = 3) -> str:
    more = f"; and {len(students) - limit} more" if len(students) > limit else ""
    return "; ".join(s.list_name for s in students[:limit]) + more


def load_roster(data: bytes, label: str = "roster.csv") -> Roster:
    """Decode and parse a file, noting anything that a person should confirm."""
    content, encoding = decode_text(data, label)
    students, guessed, kind = parse_students(content, label)
    notes = []
    if encoding != "UTF-8":
        notes.append(
            f"{label} is saved as {encoding}, not UTF-8. Check that these names look right: "
            f"{listed(sample_students(students))}."
        )
    if guessed:
        notes.append(
            f"The first word was taken as the surname where the names have no clear gap: "
            f"{listed(guessed)}."
        )
    lossy = [s for s in students if re.search("[?_]", s.full_name)]
    if lossy:
        notes.append(f"Letters may have been lost when the file was saved: {listed(lossy)}.")
    return Roster(students, content, encoding, kind, notes)


def read_roster(path: Path) -> list[Student]:
    return load_roster(path.read_bytes(), path.name).students


def sample_students(students: list[Student], limit: int = 3) -> list[Student]:
    """A few names worth looking at: those with the most accented letters come first."""

    def accents(student: Student) -> int:
        return sum(not char.isascii() for char in student.full_name)

    return sorted(students, key=accents, reverse=True)[:limit]


TURKISH_RANKS = {c: i for i, c in enumerate("abcçdefgğhıijklmnoöpqrsştuüvwxyz")}


def sort_key(student: Student, order: str = "turkish") -> tuple:
    def part(value: str) -> str | tuple[int, ...]:
        if order == "unicode":
            return value.casefold()
        value = value.replace("I", "ı").replace("İ", "i").casefold()
        return tuple(TURKISH_RANKS.get(c, ord(c) + 500) for c in value)

    return part(student.surname), part(student.given_name), student.student_id
