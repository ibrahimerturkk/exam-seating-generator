"""Editor actions: the browser's JSON in, validated JSON out."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from ..allocation import active_students, assign, reuse_assignments, suggest_rooms
from ..config import (
    compact_config,
    config_from_dict,
    config_to_dict,
    config_to_toml,
    parse_config,
)
from ..models import Assignment, Student
from ..package import ExamPackage, render_exam
from ..pdf.drawing import register_fonts
from ..pdf.seating_plan import geometry
from ..roster import is_section_list, parse_roster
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
    return dict(Counter(s.section or "No section" for s in students))


def roster_summary(content: str, filename: str = "roster.csv") -> Json:
    students = parse_roster(content, filename)
    return {
        "filename": filename,
        "students": len(students),
        "sections": section_counts(students),
        "format": "section_list" if is_section_list(content.lstrip("\ufeff")) else "table",
    }


def find_nearby_roster() -> Json:
    """Report whether the file exists without reading or revealing its contents."""
    found = any(path.is_file() for path in nearby_paths())
    return {"found": found, "filename": NEARBY_NAME}


def load_nearby_roster(body: Json) -> Json:
    path = next((path for path in nearby_paths() if path.is_file()), None)
    if path is None:
        raise ValueError("No list.csv was found in this folder or its parent. Choose a roster CSV.")
    if path.stat().st_size > MAX_UPLOAD:
        raise ValueError("Choose a roster smaller than 1 MB.")
    content = path.read_text(encoding="utf-8-sig")
    return {"found": True, **roster_summary(content, NEARBY_NAME), "content": content}


def read_uploaded_roster(body: Json) -> Json:
    content, filename = body.get("content"), body.get("filename", "roster.csv")
    if not isinstance(content, str) or not isinstance(filename, str):
        raise ValueError("Choose a CSV roster file.")
    if len(content.encode("utf-8")) > MAX_UPLOAD:
        raise ValueError("Choose a roster smaller than 1 MB.")
    return roster_summary(content, filename)


def import_library(body: Json) -> Json:
    content, config_format = body.get("content"), body.get("format")
    if not isinstance(content, str) or not isinstance(config_format, str):
        raise ValueError("Choose a JSON or TOML room library or exam config.")
    return parse_room_library(content, config_format)


def save_library(body: Json) -> Json:
    return room_library({"rooms": body.get("rooms")})


def import_config(body: Json) -> Json:
    content, config_format = body.get("content"), body.get("format")
    if not isinstance(content, str) or not isinstance(config_format, str):
        raise ValueError("Choose a TOML or JSON configuration file.")
    config, source = parse_config(content, config_format)
    return {"config": config_to_dict(config, source)}


def check(body: Json, fit: bool = False) -> Json:
    """Validate a draft, allocate it when a roster is loaded, and export the config."""
    config = config_from_dict(body.get("config"))
    source = cast(Json, body["config"])
    roster = body.get("roster", "")
    if not isinstance(roster, str):
        raise ValueError("Roster contents must be CSV text.")
    everyone = parse_roster(roster) if roster else None
    if fit:
        if everyone is None:
            raise ValueError("Upload a roster before fitting students to rooms.")
        config = replace(config, rooms=suggest_rooms(config, everyone))
    students = active_students(config, everyone) if everyone is not None else []
    assignments = assign(config, students) if everyone is not None else []
    grouped: dict[str, list[Assignment]] = {room.name: [] for room in config.rooms}
    for item in assignments:
        grouped[item.room].append(item)
    register_fonts()
    canonical = config_to_dict(config, source)
    compact = compact_config(canonical)
    return {
        "config": canonical,
        "toml": config_to_toml(compact),
        "json": json.dumps(compact, ensure_ascii=False, indent=2) + "\n",
        "roster_checked": everyone is not None,
        "saved_assignments_pending": bool(source.get("reuse_assignments_file")),
        "sections": section_counts(students),
        "rooms": [
            {
                "name": room.name,
                "paper": geometry(room, grouped[room.name])["paper"],
                "available": len(room.available_seats),
                "sections": section_counts([a.student for a in grouped[room.name]]),
            }
            for room in config.rooms
        ],
    }


def fit_rooms(body: Json) -> Json:
    return check(body, fit=True)


def generate_exam(body: Json) -> ExamPackage:
    config = config_from_dict(body.get("config"))
    source = dict(cast(Json, body["config"]))
    roster = body.get("roster")
    if not isinstance(roster, str) or not roster.strip():
        raise ValueError("Load a roster CSV before generating PDFs.")
    saved, fresh = body.get("assignments", ""), body.get("fresh", False)
    if not isinstance(saved, str) or type(fresh) is not bool:
        raise ValueError("Saved assignments must be CSV text; fresh must be true or false.")
    if fresh and saved:
        raise ValueError("Choose saved assignments or a new allocation, not both.")
    if source.get("reuse_assignments_file") and not saved and not fresh:
        raise ValueError(
            "This config reuses saved assignments. Upload that CSV or choose 'Make a new allocation'."
        )
    if fresh:
        source.pop("reuse_assignments_file", None)
    elif saved and not source.get("reuse_assignments_file"):
        source["reuse_assignments_file"] = "saved_assignments.csv"
    everyone = parse_roster(roster)
    students = active_students(config, everyone)
    assignments = reuse_assignments(config, students, saved) if saved else assign(config, students)
    checksum = hashlib.sha256(roster.encode("utf-8")).hexdigest()
    return render_exam(config, source, everyone, checksum, assignments, bool(saved))


ACTIONS: dict[str, Callable[[Json], Json]] = {
    "/api/check": check,
    "/api/fit": fit_rooms,
    "/api/import": import_config,
    "/api/library/import": import_library,
    "/api/library/save": save_library,
    "/api/nearby-roster": load_nearby_roster,
    "/api/roster": read_uploaded_roster,
}


def api_request(route: str, body: Json) -> Json:
    if route not in ACTIONS:
        raise ValueError("Unknown editor action.")
    return ACTIONS[route](body)
