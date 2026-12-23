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

from .allocation import Allocation, allocate
from .config import config_to_dict
from .models import Assignment, Config, Student, column_label, parse_seat
from .pdf.lists import door_lists, posted_ids, room_finder
from .pdf.preflight import by_room, check_printable
from .pdf.seating_plan import seating_plans
from .pdf.verify import (
    door_entry,
    finder_entry,
    page_texts,
    plan_entry,
    verify_entries,
    verify_room_pages,
)
from .published import parse_published, restore
from .roster import load_roster, sort_key
from .text import decode_text

GENERATOR = "exam-seating-generator"
CHANGED_HINT = (
    "If the student list or a room changed after you published these seats, use "
    "--update-assignments to keep everyone else where they are."
)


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
    allocation: Allocation,
    raw_config: dict[str, Any],
    everyone: list[Student],
    roster_sha256: str,
) -> ExamPackage:
    """Draw, read back, and bundle every file without touching the disk."""
    config, students = allocation.config, allocation.students
    assignments = allocation.assignments
    report = validation_report(config, everyone, students, assignments)
    check_printable(config, assignments)
    grouped = by_room(config, assignments)
    ids = posted_ids(config, students)
    # Lists for a notice board must not give away the IDs they are meant to mask.
    full_ids = {student_id: student_id for student_id in ids}
    masked = [a for a in assignments if ids[a.student.student_id] != a.student.student_id]
    prefix = config.filename_prefix
    files: dict[str, bytes] = {}

    plan_file = f"{prefix}_Seating_Plans.pdf"
    files[plan_file], papers = seating_plans(config, grouped)
    verify_room_pages(page_texts(files[plan_file]), plan_file, config.rooms, grouped, plan_entry)

    door_file = f"{prefix}_Door_Lists.pdf"
    files[door_file], door_pages = door_lists(config, grouped, ids)
    pages, counts = page_texts(files[door_file]), list(door_pages.values())
    verify_room_pages(pages, door_file, config.rooms, grouped, door_entry(ids), counts)
    verify_entries(pages, door_file, "a posted list", [], masked, door_entry(full_ids))
    report.update(
        all_student_names_and_ids_found_in_pdfs=True,
        seating_paper_sizes=papers,
        door_list_file=door_file,
        door_list_total_pages=sum(door_pages.values()),
        door_list_pages=door_pages,
        posted_ids=config.posted_ids,
    )

    if sum(bool(people) for people in grouped) > 1:
        finder_file = f"{prefix}_Room_Finder.pdf"
        files[finder_file], finder_pages = room_finder(config, assignments, ids)
        pages = page_texts(files[finder_file])
        verify_entries(pages, finder_file, "the list", assignments, [], finder_entry(ids))
        verify_entries(pages, finder_file, "a posted list", [], masked, finder_entry(full_ids))
        report.update(room_finder_file=finder_file, room_finder_pages=finder_pages)

    saved_file = f"{prefix}_Assignments.csv"
    files[saved_file] = assignments_csv(config, assignments)
    # Re-import the saved CSV to catch export omissions and identity/seat mismatches.
    exported = parse_published(files[saved_file].decode("utf-8-sig"), saved_file)
    if set(restore(students, exported)) != set(assignments):
        raise ValueError("Saved assignment CSV did not round-trip correctly.")
    report["assignment_csv_round_trip"] = True
    if allocation.changes is not None:
        report["published_seats"] = allocation.changes.report(config)

    files["Validation_Report.json"] = json_bytes(report)
    files["manifest.json"] = json_bytes(
        {
            "generator": GENERATOR,
            "version": 1,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "seed": config.seed,
            "roster_sha256": roster_sha256,
            "reused_assignments": allocation.changes is not None,
            "config": config_to_dict(config, raw_config),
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
    saved_path: Path | None = None,
    overwrite: bool = False,
    update: bool = False,
) -> dict[str, Any]:
    """Read, allocate, render, and publish one exam from files on disk."""
    roster_bytes = roster_path.read_bytes()
    roster = load_roster(roster_bytes, roster_path.name)
    saved = None
    if saved_path is not None:
        saved = decode_text(saved_path.read_bytes(), saved_path.name)[0]
        parse_published(saved, saved_path.name)  # Name the file if it is the wrong one.
    try:
        allocation = allocate(config, roster.students, saved, keep_strictly=not update)
    except ValueError as error:
        if saved is None or update:
            raise
        raise ValueError(f"{error}\n{CHANGED_HINT}") from None
    output = output.resolve()
    check_destination(output, overwrite)
    checksum = hashlib.sha256(roster_bytes).hexdigest()
    package = render_exam(allocation, raw_config, roster.students, checksum)
    publish(package.files, output)
    return {**package.report, "output": str(output), "notes": roster.notes}
