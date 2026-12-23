"""Editor actions: the browser's JSON in, validated JSON out."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from ..allocation import Allocation, PinError, allocate, planned_seats
from ..config import (
    compact_config,
    config_from_dict,
    config_to_dict,
    config_to_toml,
    filename,
    parse_config,
)
from ..fitting import suggest_rooms
from ..models import Assignment, Config, Student, active_students
from ..package import ExamPackage, render_exam
from ..pdf.preflight import by_room, check_printable
from ..published import parse_published
from ..roster import load_roster, parse_roster, sample_students
from ..text import decode_text
from .library import parse_room_library, room_library

Json = dict[str, Any]
MAX_UPLOAD = 1024 * 1024
NEARBY_NAME = "list.csv"


def nearby_paths() -> list[Path]:
    """Where a list.csv is usually kept: here, one folder up, or beside a checkout."""
    here = Path.cwd()
    checkout = Path(__file__).resolve().parents[2]
    return [folder / NEARBY_NAME for folder in (here, here.parent, checkout.parent)]


def section_counts(students: list[Student]) -> dict[str, int]:
    return dict(sorted(Counter(s.section for s in students).items()))


def uploaded_file(body: Json, wanted: str) -> tuple[bytes, str]:
    """Files arrive as base64, because a browser would guess their encoding wrong."""
    data, name = body.get("data"), body.get("filename")
    if not isinstance(data, str) or not isinstance(name, str):
        raise ValueError(f"Choose a {wanted}.")
    try:
        content = base64.b64decode(data, validate=True)
    except binascii.Error:
        raise ValueError(f"The {wanted} was not uploaded correctly. Try again.") from None
    if len(content) > MAX_UPLOAD:
        raise ValueError(f"Choose a {wanted} smaller than 1 MB.")
    return content, name


def optional_text(body: Json, key: str) -> str | None:
    """A file that was loaded earlier comes back as the text its upload returned."""
    value = body.get(key)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"The {key} must be CSV text.")
    return value or None


def roster_summary(data: bytes, name: str) -> Json:
    roster = load_roster(data, name)
    return {
        "filename": name,
        "content": roster.content,
        "students": len(roster.students),
        "sections": section_counts(roster.students),
        "names": [s.list_name for s in sample_students(roster.students)],
        "notes": roster.notes,
    }


def find_nearby_roster() -> Json:
    """Report whether the file exists without reading or revealing its contents."""
    found = any(path.is_file() for path in nearby_paths())
    return {"found": found, "filename": NEARBY_NAME}


def load_nearby_roster(body: Json) -> Json:
    path = next((path for path in nearby_paths() if path.is_file()), None)
    if path is None:
        raise ValueError("No list.csv was found in this folder or its parent. Choose a CSV file.")
    if path.stat().st_size > MAX_UPLOAD:
        raise ValueError("Choose a student list smaller than 1 MB.")
    return roster_summary(path.read_bytes(), NEARBY_NAME)


def read_uploaded_roster(body: Json) -> Json:
    return roster_summary(*uploaded_file(body, "student list"))


def read_uploaded_seats(body: Json) -> Json:
    """Seats that students already know, from the Assignments CSV of an earlier package."""
    data, name = uploaded_file(body, "file with published seats")
    content, _ = decode_text(data, name)
    seats = parse_published(content, name).seats
    if not seats:
        raise ValueError(f"{name} does not list any seats.")
    return {"filename": name, "content": content, "seats": len(seats)}


def import_library(body: Json) -> Json:
    data, name = uploaded_file(body, "room library or exam setup")
    return parse_room_library(decode_text(data, name)[0], name)


def save_library(body: Json) -> Json:
    return room_library({"rooms": body.get("rooms")})


def import_config(body: Json) -> Json:
    data, name = uploaded_file(body, "TOML or JSON exam setup")
    config, source = parse_config(decode_text(data, name)[0], name)
    result = config_to_dict(config, source)
    if config.filename_prefix == filename(config.course):
        result["filename_prefix"] = ""  # It keeps following the course name in the editor.
    return {"config": result}


def occupant(item: Assignment, pinned: set[str], notes: dict[str, str]) -> Json:
    student = item.student
    return {
        "id": student.student_id,
        "given_name": student.given_name,
        "surname": student.surname,
        "section": student.section,
        "pinned": student.student_id in pinned,
        "change": notes.get(student.student_id, ""),
    }


def described_source(config: Config, source: Json, published: str | None) -> Json:
    """The file names a saved setup should mention.

    Whoever opens that setup later needs the newest seats, not the ones that were loaded.
    """
    if published and not source.get("reuse_assignments_file"):
        return {**source, "reuse_assignments_file": f"{config.filename_prefix}_Assignments.csv"}
    return source


def plan(body: Json) -> Json:
    """Check a draft after every edit, and say who sits where.

    A draft that does not add up yet is normal while someone is still editing, so the
    first problem is part of the answer instead of an error.
    """
    try:
        config = config_from_dict(body.get("config"))
    except ValueError as error:
        return {"problem": {"kind": "settings", "message": str(error)}}
    roster, published = optional_text(body, "roster"), optional_text(body, "published")
    source = described_source(config, cast(Json, body["config"]), published)
    everyone = parse_roster(roster) if roster else []
    students: list[Student] = []
    allocation: Allocation | None = None
    printed, problem, kind = None, None, "students"
    try:
        if roster:
            students = active_students(config, everyone, check_counts=False)
        if body.get("fit"):
            kind = "fit"
            if not roster:
                raise ValueError("Load a student list before fitting students to rooms.")
            config = replace(config, rooms=suggest_rooms(config, everyone))
        if roster:
            planned = sum(room.student_count for room in config.rooms)
            if published:
                kind = "published"
            elif source.get("reuse_assignments_file"):
                kind = "published_missing"
                raise ValueError(
                    f"This exam keeps the seats in {source['reuse_assignments_file']}. "
                    "Choose that file, or plan the seats again."
                )
            else:
                kind = "counts" if planned != len(students) else "sections"
            allocation = allocate(config, everyone, published, keep_strictly=False)
            config = allocation.config
        kind = "print"
        printed = check_printable(config, allocation.assignments if allocation else [])
    except PinError as error:
        problem = {"kind": "pins", "message": str(error), "student_id": error.pin.student_id}
    except ValueError as error:
        problem = {"kind": kind, "message": str(error)}

    changes = allocation.changes.report(config) if allocation and allocation.changes else None
    notes = {
        c["student_id"]: key for key in ("added", "moved") for c in (changes or {}).get(key, [])
    }
    pinned = {pin.student_id for pin in config.pinned_seats}
    rooms = []
    for room, people in zip(
        config.rooms, by_room(config, allocation.assignments if allocation else []), strict=True
    ):
        seats: Json = {a.seat: occupant(a, pinned, notes) for a in people}
        if allocation is None:  # Still show which seats the current settings would fill.
            seats = dict.fromkeys(planned_seats(config, room))
        rooms.append(
            {
                "name": room.name,
                "available": len(room.available_seats),
                "student_count": room.student_count,
                "sections": section_counts([a.student for a in people]),
                "paper": printed.papers[room.name] if printed else None,
                "door_pages": printed.door_pages[room.name] if printed else None,
                "seats": seats,
            }
        )
    canonical = config_to_dict(config, source)
    compact = compact_config(canonical)
    return {
        "problem": problem,
        "filename_prefix": config.filename_prefix,
        "toml": config_to_toml(compact),
        "json": json.dumps(compact, ensure_ascii=False, indent=2) + "\n",
        "students": {
            "total": len(everyone),
            "active": len(students),
            "planned": sum(room.student_count for room in config.rooms),
        },
        "sections": section_counts(students),
        "rooms": rooms,
        "changes": changes,
    }


def generate_exam(body: Json) -> ExamPackage:
    config = config_from_dict(body.get("config"))
    roster, published = optional_text(body, "roster"), optional_text(body, "published")
    source = described_source(config, cast(Json, body["config"]), published)
    if roster is None:
        raise ValueError("Load a student list before generating PDFs.")
    if source.get("reuse_assignments_file") and published is None:
        raise ValueError(
            f"This exam keeps the seats in {source['reuse_assignments_file']}. "
            "Choose that file, or plan the seats again."
        )
    everyone = parse_roster(roster)
    checksum = hashlib.sha256(roster.encode("utf-8")).hexdigest()
    allocation = allocate(config, everyone, published, keep_strictly=False)
    return render_exam(allocation, source, everyone, checksum)


ACTIONS: dict[str, Callable[[Json], Json]] = {
    "/api/plan": plan,
    "/api/import": import_config,
    "/api/library/import": import_library,
    "/api/library/save": save_library,
    "/api/nearby-roster": load_nearby_roster,
    "/api/published": read_uploaded_seats,
    "/api/roster": read_uploaded_roster,
}


def api_request(route: str, body: Json) -> Json:
    if route not in ACTIONS:
        raise ValueError("Unknown editor action.")
    return ACTIONS[route](body)
