"""Create exam seating PDFs from a roster and a TOML or JSON configuration."""

from __future__ import annotations

import argparse
from pathlib import Path

from .config import read_config
from .package import build


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", required=True, type=Path, help="TOML or JSON exam and room settings"
    )
    parser.add_argument("--roster", type=Path, help="Override roster_file from the configuration")
    parser.add_argument(
        "--reuse-assignments", type=Path, help="Reuse a previously saved assignment CSV"
    )
    parser.add_argument(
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
    args = parser.parse_args(argv)
    try:
        config, raw = read_config(args.config)
        base = args.config.resolve().parent
        roster = args.roster or (base / raw["roster_file"] if raw.get("roster_file") else None)
        if roster is None:
            raise ValueError("Provide --roster or set roster_file in the configuration.")
        if args.fresh and args.reuse_assignments:
            raise ValueError("Choose --fresh or --reuse-assignments, not both.")
        saved = args.reuse_assignments
        if saved is None and not args.fresh and raw.get("reuse_assignments_file"):
            saved = base / raw["reuse_assignments_file"]
        result = build(config, raw, roster, args.output, saved, args.overwrite)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Error: {error}\n")
    print(
        f"Verified {result['assigned_students']} students and "
        f"{result['unique_room_seats']} unique seats."
    )
    for room, count in result["room_counts"].items():
        print(f"  {room}: {count}")
    print(f"Files: {result['output']}")
    for note in result["notes"]:
        print(f"Check: {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
