"""Turn an allocation into a verified set of files, then publish them together."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

from .allocation import assign, reuse_assignments
from .models import Assignment, Config, Student, active_students, column_label, parse_seat
from .pdf.drawing import register_fonts
from .pdf.lists import door_lists
from .pdf.seating_plan import seating_plans
from .pdf.verify import door_entry, plan_entry, verify_room_pages
from .roster import load_roster, sort_key
from .text import decode_text

GENERATOR = "exam-seating-generator"


@dataclass(frozen=True)
class ExamPackage:
    """Finished files, held in memory until someone publishes or downloads them."""

    report: dict[str, Any]
    files: dict[str, bytes]


def assignments_csv(config: Config, assignments: list[Assignment]) -> bytes:
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(
        ("student_id", "given_name", "surname", "section", "room", "row", "position", "seat")
    )
    for item in sorted(assignments, key=lambda a: sort_key(a.student, config.sort_order)):
        row, col = parse_seat(item.seat)
        writer.writerow(
            (
                item.student.student_id,
                item.student.given_name,
                item.student.surname,
                item.student.section,
                item.room,
                row,
                column_label(col),
                item.seat,
            )
        )
    return stream.getvalue().encode("utf-8-sig")


def zip_files(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    with ZipFile(buffer) as archive:
        if archive.testzip() is not None:
            raise ValueError("ZIP integrity check failed.")
        if sorted(archive.namelist()) != sorted(files) or any(
            archive.read(name) != content for name, content in files.items()
        ):
            raise ValueError("ZIP contents do not match the generated files.")
    return buffer.getvalue()


def repeated(values: list[Any]) -> list[Any]:
    return sorted(value for value, count in Counter(values).items() if count > 1)


def validation_report(
    config: Config, everyone: list[Student], students: list[Student], assignments: list[Assignment]
) -> dict[str, Any]:
    """Recount the finished allocation instead of restating what was intended."""
    expected = {s.student_id for s in students}
    assigned = [a.student.student_id for a in assignments]
    seats = [f"{a.room} {a.seat}" for a in assignments]
    report = {
        "input_students": len(everyone),
        "excluded_students": len(everyone) - len(students),
        "assigned_students": len(assignments),
        "unique_room_seats": len(set(seats)),
        "room_counts": {r.name: sum(a.room == r.name for a in assignments) for r in config.rooms},
        "section_policy": config.section_policy,
        "room_sections": {
            r.name: sorted({a.student.section for a in assignments if a.room == r.name})
            for r in config.rooms
        },
        "missing_students": sorted(expected - set(assigned)),
        "extra_students": sorted(set(assigned) - expected),
        "duplicate_students": repeated(assigned),
        "duplicate_seats": repeated(seats),
    }
    problems = ("missing_students", "extra_students", "duplicate_students", "duplicate_seats")
    if any(report[key] for key in problems):
        raise ValueError("The allocation does not place every student exactly once.")
    return {"result": "PASS", **report}


def render_exam(
    config: Config,
    raw_config: dict[str, Any],
    everyone: list[Student],
    roster_sha256: str,
    assignments: list[Assignment],
    reused: bool,
) -> ExamPackage:
    """Draw, read back, and bundle every file without touching the disk."""
    register_fonts()
    students = active_students(config, everyone)
    report = validation_report(config, everyone, students, assignments)
    grouped = [[a for a in assignments if a.room == room.name] for room in config.rooms]
    prefix = config.filename_prefix
    names = {
        "plans": f"{prefix}_Seating_Plans.pdf",
        "doors": f"{prefix}_Door_Lists.pdf",
        "assignments": f"{prefix}_Assignments.csv",
    }
    plans, papers = seating_plans(config, grouped)
    verify_room_pages(plans, names["plans"], config.rooms, grouped, plan_entry)
    doors, door_pages = door_lists(config, grouped)
    verify_room_pages(
        doors, names["doors"], config.rooms, grouped, door_entry, list(door_pages.values())
    )
    saved = assignments_csv(config, assignments)
    # Re-import the saved CSV to catch export omissions and identity/seat mismatches.
    exported = reuse_assignments(config, students, saved.decode("utf-8-sig"), names["assignments"])
    if set(exported) != set(assignments):
        raise ValueError("Saved assignment CSV did not round-trip correctly.")
    files = {names["plans"]: plans, names["doors"]: doors, names["assignments"]: saved}
    report.update(
        all_student_names_and_ids_found_in_pdfs=True,
        assignment_csv_round_trip=True,
        seating_paper_sizes=papers,
        door_list_file=names["doors"],
        door_list_total_pages=sum(door_pages.values()),
        door_list_pages=door_pages,
    )
    files["Validation_Report.json"] = json_bytes(report)
    files["manifest.json"] = json_bytes(
        {
            "generator": GENERATOR,
            "version": 1,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "seed": config.seed,
            "roster_sha256": roster_sha256,
            "reused_assignments": reused,
            "config": raw_config,
            "files": list(files),
            "assignments": [
                {**asdict(a.student), "room": a.room, "seat": a.seat} for a in assignments
            ],
        }
    )
    files[f"{prefix}_Exam_Package.zip"] = zip_files(files)
    return ExamPackage(report, files)


def json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")


def check_destination(output: Path, overwrite: bool) -> None:
    """Refuse to replace anything this program did not create."""
    if not output.exists():
        return
    if not overwrite:
        raise ValueError(
            f"Output already exists: {output}. Choose a new folder or pass --overwrite."
        )
    try:
        previous = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    if not isinstance(previous, dict) or previous.get("generator") != GENERATOR:
        raise ValueError("--overwrite only replaces folders previously created by this generator.")


def publish(files: dict[str, bytes], output: Path) -> None:
    """Rename the complete build into place, never a collection of partial files."""
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".exam-seating-", dir=output.parent) as temporary:
        stage = Path(temporary)
        for name, content in files.items():
            (stage / name).write_bytes(content)
        backup = None
        if output.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup = output.with_name(f"{output.name}.backup-{stamp}")
            output.rename(backup)
        try:
            stage.rename(output)
        except OSError:
            if backup is not None:
                backup.rename(output)
            raise


def build(
    config: Config,
    raw_config: dict[str, Any],
    roster_path: Path,
    output: Path,
    reuse_path: Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Read, allocate, render, and publish one exam from files on disk."""
    roster_bytes = roster_path.read_bytes()
    roster = load_roster(roster_bytes, roster_path.name)
    students = active_students(config, roster.students)
    if reuse_path:
        saved, _ = decode_text(reuse_path.read_bytes(), reuse_path.name)
        assignments = reuse_assignments(config, students, saved, reuse_path.name)
    else:
        assignments = assign(config, students)
    output = output.resolve()
    check_destination(output, overwrite)
    package = render_exam(
        config,
        raw_config,
        roster.students,
        hashlib.sha256(roster_bytes).hexdigest(),
        assignments,
        reuse_path is not None,
    )
    publish(package.files, output)
    return {**package.report, "output": str(output), "notes": roster.notes}
