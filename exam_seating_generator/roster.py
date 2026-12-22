"""Read student lists: ordinary tables and section-headed exports."""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from .models import Student, clean


def header_key(value: str) -> str:
    key = re.sub(r"[^a-z0-9]", "", value.lower())
    return {
        "id": "student_id",
        "studentid": "student_id",
        "studentno": "student_id",
        "givenname": "given_name",
        "firstname": "given_name",
        "name": "given_name",
        "lastname": "surname",
        "surname": "surname",
        "section": "section",
        "room": "room",
        "seat": "seat",
        "seatcode": "seat",
    }.get(key, key)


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
        if delimiter == "\t":
            # Extra trailing tabs are whitespace padding, provided they do not
            # remove an expected field or discard any nonempty cell.
            minimum = len(headers) if headers is not None else 0
            while len(row) > minimum and not row[-1].strip():
                row.pop()
        if headers is None:
            headers = [header_key(value.strip()) for value in row]
            if len(set(headers)) != len(headers):
                raise ValueError(f"Duplicate column header in {label}.")
            continue
        if len(row) != len(headers):
            raise ValueError(f"{label}, row {reader.line_num}: wrong number of columns.")
        records.append({key: clean(value) for key, value in zip(headers, row, strict=True)})
    return headers or [], records


def read_roster(path: Path) -> list[Student]:
    return parse_roster(path.read_text(encoding="utf-8-sig"), path.name)


def is_section_list(content: str) -> bool:
    first = next((line.strip() for line in content.splitlines() if line.strip()), "")
    return first.startswith("Section:")


def parse_section_list(content: str, label: str) -> list[Student]:
    students, section = [], ""
    for index, line in enumerate(content.splitlines(), 1):
        if not line.strip():
            continue
        match = re.fullmatch(r"\s*Section:\s*(\S+)\s*", line)
        if match:
            section = match[1]
            continue
        fields = [v.strip() for v in line.split("\t") if v.strip()]
        if len(fields) == 4 and fields[0].isdigit():
            _, surname, given, student_id = fields
        else:
            # Some section exports mix tabs and spaces within the name columns.
            parts = line.split()
            if len(parts) < 4 or not parts[0].isdigit():
                raise ValueError(f"{label}, line {index}: unrecognized roster row.")
            surname, given, student_id = parts[1], " ".join(parts[2:-1]), parts[-1]
        students.append(Student(clean(student_id), clean(given), clean(surname), section))
    return students


def parse_table(content: str, label: str) -> list[Student]:
    headers, records = parse_csv(content, label)
    if not {"student_id", "given_name", "surname"} <= set(headers):
        raise ValueError(
            "Roster needs headers student_id,given_name,surname (section is optional)."
        )
    return [
        Student(r["student_id"], r["given_name"], r["surname"], r.get("section", ""))
        for r in records
    ]


def parse_roster(content: str, label: str = "roster.csv") -> list[Student]:
    content = content.lstrip("\ufeff")
    parse = parse_section_list if is_section_list(content) else parse_table
    students = parse(content, label)
    if not students:
        raise ValueError("Roster is empty.")
    seen = set()
    for student in students:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", student.student_id):
            raise ValueError(f"Invalid student ID: {student.student_id!r}")
        if student.student_id in seen:
            raise ValueError(f"Duplicate student ID: {student.student_id}")
        if not student.given_name or not student.surname:
            raise ValueError(f"Missing name for student {student.student_id}.")
        seen.add(student.student_id)
    return students


TURKISH_RANKS = {c: i for i, c in enumerate("abcçdefgğhıijklmnoöpqrsştuüvwxyz")}


def sort_key(student: Student, order: str = "turkish") -> tuple:
    def part(value: str) -> str | tuple[int, ...]:
        if order == "unicode":
            return value.casefold()
        value = value.replace("I", "ı").replace("İ", "i").casefold()
        return tuple(TURKISH_RANKS.get(c, ord(c) + 500) for c in value)

    return part(student.surname), part(student.given_name), student.student_id
