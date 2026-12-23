"""Read, validate, and write exam configurations in TOML or JSON."""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict
from datetime import date, time
from pathlib import Path
from typing import Any

from .models import (
    PAPER_SIZES,
    POSTED_IDS,
    SEATING_POLICIES,
    SECTION_POLICIES,
    SORT_ORDERS,
    Config,
    Pin,
    Room,
    parse_seat,
)
from .text import clean, decode_text, to_ascii

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

REQUIRED_SETTINGS = ("course", "exam_title", "date", "time", "seed", "rooms")
EXAM_SETTINGS = {
    *REQUIRED_SETTINGS,
    "filename_prefix",
    "seating_policy",
    "paper_size",
    "sort_order",
    "excluded_student_ids",
    "roster_file",
    "reuse_assignments_file",
    "room_defaults",
    "section_policy",
    "posted_ids",
    "pinned_seats",
}
ROOM_SETTINGS = {
    "rows",
    "columns",
    "student_count",
    "aisles_after",
    "blocked_seats",
    "seating_policy",
    "paper_size",
    "section",
}


def filename(value: str) -> str:
    """A prefix that is safe on every system: 'Çevre 201' -> 'Cevre201'."""
    return re.sub(r"[^A-Za-z0-9_-]", "", to_ascii(value)) or "Exam"


def integer(value: object, label: str, minimum: int = 1) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} must be an integer >= {minimum}.")
    return value


def choice(value: object, allowed: tuple[str, ...], label: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        options = f"{', '.join(allowed[:-1])}{',' * (len(allowed) > 2)} or {allowed[-1]}"
        raise ValueError(f"{label} must be {options}.")
    return value


def check_keys(data: dict, allowed: set[str], label: str) -> None:
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(f"Unknown {label} setting(s): {', '.join(sorted(unknown))}")


def json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Do not silently accept a misspelled copy/paste that repeats a setting."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate configuration setting: {key}")
        result[key] = value
    return result


def load_settings(content: str, name: str) -> Any:
    """Decode the text of a TOML or JSON file: an exam setup or a room library."""
    content = content.lstrip("\ufeff")
    kind = Path(name).suffix.lower()
    try:
        if kind == ".toml":
            return tomllib.loads(content)
        if kind == ".json":
            return json.loads(content, object_pairs_hook=json_object)
    except (tomllib.TOMLDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"{name} is not valid {kind[1:].upper()}. {error}.") from None
    raise ValueError(f"Cannot open {name}. Choose a .toml or .json file.")


def parse_config(content: str, name: str) -> tuple[Config, dict[str, Any]]:
    """Read uploaded or on-disk configuration using the same strict validation."""
    raw = load_settings(content, name)
    return config_from_dict(raw), raw


def read_config(path: Path) -> tuple[Config, dict[str, Any]]:
    return parse_config(decode_text(path.read_bytes(), path.name)[0], path.name)


def validate_room_settings(item: dict[str, Any], label: str) -> None:
    """Validate defaults even when every room overrides a particular value."""
    for key in ("rows", "columns", "student_count"):
        if key in item:
            integer(item[key], f"{label}.{key}", 0 if key == "student_count" else 1)
    for key, limit in (("rows", 100), ("columns", 52)):
        if key in item and item[key] > limit:
            raise ValueError(f"{label}: supported grid limit is 100 rows and 52 columns.")
    if "aisles_after" in item:
        aisles = item["aisles_after"]
        if (
            not isinstance(aisles, list)
            or any(type(v) is not int or v < 1 for v in aisles)
            or len(set(aisles)) != len(aisles)
        ):
            raise ValueError(f"{label}.aisles_after must contain unique positive column numbers.")
    if "blocked_seats" in item:
        blocked = item["blocked_seats"]
        if not isinstance(blocked, list) or any(not isinstance(v, str) for v in blocked):
            raise ValueError(f"{label}.blocked_seats must be a list of seat codes.")
        for code in blocked:
            parse_seat(code)
        if len(set(blocked)) != len(blocked):
            raise ValueError(f"{label}: duplicate blocked seat.")
    if "seating_policy" in item:
        choice(item["seating_policy"], SEATING_POLICIES, f"{label}: seating_policy")
    if "paper_size" in item:
        choice(item["paper_size"], PAPER_SIZES, f"{label}: paper_size")
    if "section" in item and not isinstance(item["section"], str):
        raise ValueError(f"{label}.section must be a string.")


def room_from_dict(item: Any, shared: dict[str, Any], section_policy: str) -> Room:
    """Combine one room with the settings it inherits, then check the real grid."""
    if not isinstance(item, dict):
        raise ValueError("Every room must be an object/table.")
    check_keys(item, {"name"} | ROOM_SETTINGS, "room")
    validate_room_settings(item, "room")
    item = {**shared, **item}
    for key in ("name", "rows", "columns", "student_count"):
        if key not in item:
            raise ValueError(f"Missing room setting: {key}")
    if not isinstance(item["name"], str) or not item["name"].strip():
        raise ValueError("Room name must be a nonempty string.")
    name, rows, columns = clean(item["name"]), item["rows"], item["columns"]
    aisles, blocked = item.get("aisles_after", []), item.get("blocked_seats", [])
    if any(v >= columns for v in aisles):
        raise ValueError(
            f"{name}.aisles_after must contain unique column numbers from 1 to {columns - 1}."
        )
    for code in blocked:
        row, column = parse_seat(code)
        if row > rows or column >= columns:
            raise ValueError(f"{name}: blocked seat {code} is outside the grid.")
    section = clean(item.get("section", ""))
    if section and section_policy == "mixed":
        raise ValueError(f"{name}: choose a separate section policy to set a room's section.")
    room = Room(
        name,
        rows,
        columns,
        item["student_count"],
        tuple(sorted(aisles)),
        tuple(blocked),
        item["seating_policy"],
        item["paper_size"],
        section,
    )
    if room.student_count > len(room.available_seats):
        raise ValueError(
            f"{name}: {room.student_count} students exceed "
            f"{len(room.available_seats)} available seats."
        )
    return room


def rooms_from_dict(raw: dict[str, Any], section_policy: str) -> tuple[Room, ...]:
    if not isinstance(raw["rooms"], list) or not raw["rooms"]:
        raise ValueError("rooms must be a nonempty list.")
    defaults = raw.get("room_defaults", {})
    if not isinstance(defaults, dict):
        raise ValueError("room_defaults must be an object/table.")
    check_keys(defaults, ROOM_SETTINGS, "room_defaults")
    validate_room_settings(defaults, "room_defaults")
    shared = {
        "seating_policy": choice(
            raw.get("seating_policy", "front_first"), SEATING_POLICIES, "seating_policy"
        ),
        "paper_size": choice(raw.get("paper_size", "auto"), PAPER_SIZES, "paper_size"),
        **defaults,
    }
    rooms = tuple(room_from_dict(item, shared, section_policy) for item in raw["rooms"])
    if len({r.name for r in rooms}) != len(rooms):
        raise ValueError("Room names must be unique.")
    return rooms


def pins_from_dict(raw: dict[str, Any], rooms: tuple[Room, ...]) -> tuple[Pin, ...]:
    items = raw.get("pinned_seats", [])
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ValueError("pinned_seats must be a list of tables.")
    usable = {room.name: set(room.available_seats) for room in rooms}
    pins = []
    for item in items:
        check_keys(item, {"student_id", "room", "seat"}, "pinned seat")
        values = [item.get(key) for key in ("student_id", "room", "seat")]
        if any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError("Every pinned seat needs a student_id, a room, and a seat.")
        pin = Pin(*map(clean, values))
        if pin.room not in usable:
            raise ValueError(f"Student {pin.student_id} is pinned to an unknown room: {pin.room}.")
        if pin.seat not in usable[pin.room]:
            raise ValueError(
                f"Student {pin.student_id} is pinned to {pin.room} {pin.seat}, "
                "which is blocked or outside the grid."
            )
        pins.append(pin)
    if len({pin.student_id for pin in pins}) != len(pins):
        raise ValueError("A student can be pinned to only one seat.")
    if len({(pin.room, pin.seat) for pin in pins}) != len(pins):
        raise ValueError("Two students are pinned to the same seat.")
    return tuple(pins)


def exam_datetime(raw: dict[str, Any]) -> tuple[date, time]:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw["date"]):
        raise ValueError("date must be YYYY-MM-DD (quote it in TOML).")
    if not re.fullmatch(r"\d{2}:\d{2}", raw["time"]):
        raise ValueError("time must be HH:MM in 24-hour format.")
    return date.fromisoformat(raw["date"]), time.fromisoformat(raw["time"])


def config_from_dict(raw: Any) -> Config:
    if not isinstance(raw, dict):
        raise ValueError("Configuration must be an object/table.")
    check_keys(raw, EXAM_SETTINGS, "exam")
    for key in REQUIRED_SETTINGS:
        if key not in raw:
            raise ValueError(f"Missing configuration setting: {key}")
    for key in ("course", "exam_title", "date", "time"):
        if not isinstance(raw[key], str) or not raw[key].strip():
            raise ValueError(f"{key} must be a nonempty string.")
    if type(raw["seed"]) not in (str, int) or not str(raw["seed"]):
        raise ValueError("seed must be a nonempty string or an integer.")
    for key in ("roster_file", "reuse_assignments_file"):
        if key in raw and (not isinstance(raw[key], str) or not raw[key].strip()):
            raise ValueError(f"{key} must be a nonempty file path string.")
    exam_date, exam_time = exam_datetime(raw)
    section_policy = choice(raw.get("section_policy", "mixed"), SECTION_POLICIES, "section_policy")
    sort_order = raw.get("sort_order", "turkish")
    if sort_order not in SORT_ORDERS:
        raise ValueError("sort_order must be 'turkish' or 'unicode'.")
    excluded = raw.get("excluded_student_ids", [])
    if (
        not isinstance(excluded, list)
        or any(not isinstance(s, str) or not s.strip() for s in excluded)
        or len(set(excluded)) != len(excluded)
    ):
        raise ValueError("excluded_student_ids must be a list of unique, nonempty strings.")
    prefix = raw.get("filename_prefix")
    if prefix is None:
        prefix = filename(raw["course"])
    if not isinstance(prefix, str) or filename(prefix) != prefix:
        raise ValueError(
            "filename_prefix may contain only letters, numbers, hyphens, and underscores."
        )
    rooms = rooms_from_dict(raw, section_policy)
    return Config(
        clean(raw["course"]),
        clean(raw["exam_title"]),
        exam_date,
        exam_time,
        str(raw["seed"]),
        prefix,
        rooms,
        sort_order,
        tuple(excluded),
        section_policy,
        choice(raw.get("posted_ids", "full"), POSTED_IDS, "posted_ids"),
        pins_from_dict(raw, rooms),
    )


def config_to_dict(config: Config, source: dict[str, Any]) -> dict[str, Any]:
    """Every setting spelled out, keeping the file paths the source config named."""
    result = {
        "course": config.course,
        "exam_title": config.exam_title,
        "date": config.date.isoformat(),
        "time": config.time.strftime("%H:%M"),
        "seed": config.seed,
        "filename_prefix": config.filename_prefix,
        "sort_order": config.sort_order,
        "section_policy": config.section_policy,
        "posted_ids": config.posted_ids,
        "excluded_student_ids": list(config.excluded_student_ids),
        "rooms": [
            {
                **asdict(room),
                "aisles_after": list(room.aisles_after),
                "blocked_seats": list(room.blocked_seats),
            }
            for room in config.rooms
        ],
    }
    if config.pinned_seats:
        result["pinned_seats"] = [asdict(pin) for pin in config.pinned_seats]
    for key in ("roster_file", "reuse_assignments_file"):
        if source.get(key):
            result[key] = source[key]
    return result


def compact_config(config: dict[str, Any]) -> dict[str, Any]:
    """Move settings that every room shares into room_defaults."""
    result = {k: v for k, v in config.items() if k != "rooms"}
    rooms = [dict(room) for room in config["rooms"]]
    defaults: dict[str, Any] = {}
    if len(rooms) > 1:
        for key in (
            "rows",
            "columns",
            "student_count",
            "aisles_after",
            "seating_policy",
            "paper_size",
        ):
            if all(room[key] == rooms[0][key] for room in rooms):
                defaults[key] = rooms[0][key]
                for room in rooms:
                    del room[key]
    for room in rooms:
        for key in ("blocked_seats", "section"):
            if not room.get(key):
                room.pop(key, None)
    if defaults:
        result["room_defaults"] = defaults
    result["rooms"] = rooms
    return result


def config_to_toml(config: dict[str, Any]) -> str:
    def value(item: Any) -> str:
        return json.dumps(item, ensure_ascii=False)

    lines = ["# Created with the exam seating planner. Paths are relative to this file."]
    for key, item in config.items():
        if key not in ("rooms", "room_defaults", "pinned_seats"):
            lines.append(f"{key} = {value(item)}")
    if config.get("room_defaults"):
        lines += ["", "[room_defaults]"]
        lines += [f"{key} = {value(item)}" for key, item in config["room_defaults"].items()]
    for table in ("rooms", "pinned_seats"):
        for entry in config.get(table, []):
            lines += ["", f"[[{table}]]"]
            lines += [f"{key} = {value(item)}" for key, item in entry.items()]
    return "\n".join(lines) + "\n"
