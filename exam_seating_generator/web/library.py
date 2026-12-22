"""Reusable room layouts, kept free of exam counts and section choices."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..config import ROOM_SETTINGS, check_keys, config_from_dict, load_settings

STARTER_ROOMS = Path(__file__).resolve().parent / "starter_rooms.toml"
LAYOUT_SETTINGS = (ROOM_SETTINGS - {"student_count", "section"}) | {"name"}


def layout_only(settings: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in settings.items() if key in LAYOUT_SETTINGS}


def room_library(raw: Any) -> dict[str, Any]:
    """Accept a standalone library or take the rooms out of a complete exam config."""
    if not isinstance(raw, dict):
        raise ValueError("A room library must be an object/table containing rooms.")
    if "course" in raw:
        config_from_dict(raw)
    else:
        check_keys(raw, {"version", "room_defaults", "rooms"}, "room library")
        if type(raw.get("version", 1)) is not int or raw.get("version", 1) != 1:
            raise ValueError("Room library version must be 1.")
    rooms, defaults = raw.get("rooms"), raw.get("room_defaults", {})
    if not isinstance(rooms, list) or not rooms or not isinstance(defaults, dict):
        raise ValueError("A room library needs a nonempty rooms list and valid room_defaults.")
    check_keys(defaults, ROOM_SETTINGS, "room_defaults")
    prepared = []
    for room in rooms:
        if not isinstance(room, dict):
            raise ValueError("Every library room must be an object/table.")
        check_keys(room, ROOM_SETTINGS | {"name"}, "room")
        prepared.append({**layout_only(room), "student_count": 0})
    # The exam config parser is the only judge of a valid room.
    config = config_from_dict(
        {
            "course": "Rooms",
            "exam_title": "Room library",
            "date": "2000-01-01",
            "time": "00:00",
            "seed": "rooms",
            "rooms": prepared,
            "room_defaults": layout_only(defaults),
        }
    )
    return {
        "version": 1,
        "rooms": [
            {
                **layout_only(asdict(room)),
                "aisles_after": list(room.aisles_after),
                "blocked_seats": list(room.blocked_seats),
            }
            for room in config.rooms
        ],
    }


def parse_room_library(content: str, config_format: str) -> dict[str, Any]:
    return room_library(load_settings(content, config_format))


def starter_library() -> dict[str, Any]:
    return parse_room_library(STARTER_ROOMS.read_text(encoding="utf-8"), "toml")
