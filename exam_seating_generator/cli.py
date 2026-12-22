"""Create exam seating PDFs from a roster and a TOML or JSON configuration."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from .config import read_config
from .package import build


def parse_arguments(argv: list[str] | None) -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    parser = argparse.ArgumentParser(prog="exam-seating", description=__doc__)
    parser.add_argument(
        "--config", required=True, type=Path, help="TOML or JSON exam and room settings"
    )
    parser.add_argument("--roster", type=Path, help="Override roster_file from the configuration")
    seats = parser.add_mutually_exclusive_group()
    seats.add_argument(
        "--reuse-assignments",
        type=Path,
        metavar="CSV",
        help="Reprint published seats; the roster and room counts must still match",
    )
    seats.add_argument(
        "--update-assignments",
        type=Path,
        metavar="CSV",
        help="Keep published seats, and seat students who joined later in free places",
    )
    seats.add_argument(
        "--fresh",
        action="store_true",
        help="Ignore reuse_assignments_file and generate from the seed",
    )
    parser.add_argument("--output", required=True, type=Path, help="Destination folder")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace a previous generated folder, retaining a backup",
    )
    return parser, parser.parse_args(argv)


def describe_changes(changes: dict[str, Any]) -> list[str]:
    """Say what changed since the seats were published, and what to print again."""
    counts = [f"{changes['kept']} kept"]
    counts += [f"{len(changes[k])} {k}" for k in ("added", "moved", "removed") if changes[k]]
    lines = [f"Published seats: {', '.join(counts)}."]

    def person(item: dict[str, str]) -> str:
        return f"{item['name']} ({item['student_id']})" if item["name"] else item["student_id"]

    for item in changes["added"]:
        lines.append(f"  Added: {person(item)} -> {item['room']} {item['seat']}")
    for item in changes["moved"]:
        old, new = f"{item['from_room']} {item['from_seat']}", f"{item['room']} {item['seat']}"
        lines.append(f"  Moved: {person(item)} from {old} to {new}")
    for item in changes["removed"]:
        lines.append(f"  Removed: {person(item)} from {item['room']} {item['seat']}")
    for item in changes["renamed"]:
        lines.append(f"  Renamed: {item['from_name']} is now {person(item)}")
    if changes["rooms_to_reprint"]:
        lines.append(f"  Print again: {', '.join(changes['rooms_to_reprint'])}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser, args = parse_arguments(argv)
    try:
        config, raw = read_config(args.config)
        base = args.config.resolve().parent
        roster = args.roster or (base / raw["roster_file"] if raw.get("roster_file") else None)
        if roster is None:
            raise ValueError("Provide --roster or set roster_file in the configuration.")
        saved = args.update_assignments or args.reuse_assignments
        if saved is None and not args.fresh and raw.get("reuse_assignments_file"):
            saved = base / raw["reuse_assignments_file"]
        update = args.update_assignments is not None
        result = build(config, raw, roster, args.output, saved, args.overwrite, update)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Error: {error}\n")
    print(
        f"Verified {result['assigned_students']} students and "
        f"{result['unique_room_seats']} unique seats."
    )
    planned = {room.name: room.student_count for room in config.rooms}
    for room, count in result["room_counts"].items():
        changed = f" (set student_count = {count} in your config)" * (count != planned[room])
        print(f"  {room}: {count}{changed}")
    if "published_seats" in result:
        print("\n".join(describe_changes(result["published_seats"])))
    print(f"Files: {result['output']}")
    for note in result["notes"]:
        print(f"Check: {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
