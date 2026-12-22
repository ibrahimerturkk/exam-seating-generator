"""Portrait lists that are posted for students: one per door, and one for everybody."""

from __future__ import annotations

import io
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from ..models import Assignment, Config, Room, Student, column_label
from ..roster import sort_key
from .drawing import (
    INK,
    LINE,
    MUTED,
    PALE,
    date_label,
    draw_text,
    exam_title,
    fit_size,
    text_width,
    wrap,
)

WIDTH, HEIGHT = A4
MARGIN = 34
TABLE_TOP = HEIGHT - 86
HEADING = 24
FIRST_ROW = TABLE_TOP - HEADING
LAST_ROW = 72  # The notes and page number stay below this line.
TEXT, LEADING = 10.5, 12
ROW_HEIGHTS = (19.7, 18.4, 17.0, 15.6)  # From roomy to compact, all with the same text size.


@dataclass(frozen=True)
class Column:
    title: str
    width: float
    value: Callable[[Assignment], str]
    centered: bool = False
    bold: bool = False


Row = list[list[str]]  # The wrapped lines of every cell.


def hidden(student_id: str, visible: int) -> str:
    return "*" * (len(student_id) - visible) + student_id[len(student_id) - visible :]


def posted_ids(config: Config, students: list[Student]) -> dict[str, str]:
    """How each ID appears on lists that everyone can read.

    Masked IDs show the last four characters, or more for people who share a name
    and would otherwise look the same.
    """
    if config.posted_ids == "full":
        return {s.student_id: s.student_id for s in students}
    namesakes: dict[str, list[str]] = {}
    for student in students:
        namesakes.setdefault(student.full_name, []).append(student.student_id)
    result = {}
    for ids in namesakes.values():
        for student_id in ids:
            visible = 4 if len(student_id) > 6 else len(student_id) // 2
            while (
                sum(
                    hidden(other, min(visible, len(other))) == hidden(student_id, visible)
                    for other in ids
                )
                > 1
            ):
                visible += 1
            result[student_id] = hidden(student_id, visible)
    return result


def door_columns(ids: Mapping[str, str]) -> list[Column]:
    return [
        Column("Surname", 147, lambda a: a.student.surname),
        Column("Given name", 167, lambda a: a.student.given_name),
        Column("Student ID", 127, lambda a: ids[a.student.student_id], centered=True),
        Column("Seat", WIDTH - 2 * MARGIN - 441, lambda a: a.seat, centered=True, bold=True),
    ]


def finder_columns(config: Config, ids: Mapping[str, str]) -> list[Column]:
    """Give long room names the space they need, because wrapped rows cost extra sheets."""
    room = max(text_width(room.name, TEXT, True) for room in config.rooms)
    room = min(max(room + 18, 70), 180)
    names = WIDTH - 2 * MARGIN - room - 90 - 50
    return [
        Column("Surname", names * 0.48, lambda a: a.student.surname),
        Column("Given name", names * 0.52, lambda a: a.student.given_name),
        Column("Student ID", 90, lambda a: ids[a.student.student_id], centered=True),
        Column("Room", room, lambda a: a.room, centered=True, bold=True),
        Column("Seat", 50, lambda a: a.seat, centered=True, bold=True),
    ]


def row_height(row: Row, spacing: float) -> float:
    return spacing + (max(map(len, row)) - 1) * LEADING


def paginate(rows: list[Row], spacing: float) -> list[list[Row]]:
    pages: list[list[Row]] = [[]]
    used = 0.0
    for row in rows:
        height = row_height(row, spacing)
        if pages[-1] and used + height > FIRST_ROW - LAST_ROW:
            pages.append([])
            used = 0.0
        pages[-1].append(row)
        used += height
    return pages


def arrange(columns: list[Column], people: list[Assignment]) -> tuple[float, list[list[Row]]]:
    """Use the roomiest spacing that does not cost an extra sheet."""
    rows = [
        [wrap(col.value(item), col.width - 14, TEXT, col.bold, 3) for col in columns]
        for item in people
    ]
    options = [(spacing, paginate(rows, spacing)) for spacing in ROW_HEIGHTS]
    fewest = min(len(pages) for _, pages in options)
    return next(option for option in options if len(option[1]) == fewest)


def fit_heading(config: Config, heading: str) -> tuple[list[str], float, float]:
    """Fit the exam title, on up to two lines, beside a large room name."""
    title, width = exam_title(config), WIDTH - 2 * MARGIN
    heading_size = fit_size(heading, width * 0.55, 36, 15, True)
    left = width - text_width(heading, heading_size, True) - 18
    if text_width(title, 12, True) <= left:
        return [title], fit_size(title, left, 17, 12, True), heading_size
    for size in (12, 11, 10, 9):
        try:
            return wrap(title, left, size, True), size, heading_size
        except ValueError:
            continue
    raise ValueError(f"{title!r} is too long to print beside {heading!r}. Shorten it.")


def draw_page(
    c: canvas.Canvas,
    config: Config,
    heading: str,
    columns: list[Column],
    rows: list[Row],
    spacing: float,
    notes: list[str],
) -> None:
    title, title_size, heading_size = fit_heading(config, heading)
    for index, line in enumerate(title, 1):
        draw_text(c, MARGIN, HEIGHT - 45 + (len(title) - index) * 14, line, title_size, True)
    draw_text(c, WIDTH - MARGIN, HEIGHT - 58, heading, heading_size, True, align="right")
    draw_text(
        c, MARGIN, HEIGHT - 62, f"Date: {date_label(config)}     Time: {config.time:%H:%M}", TEXT
    )
    c.setFillColor(INK)
    c.rect(MARGIN, FIRST_ROW, WIDTH - 2 * MARGIN, HEADING, stroke=0, fill=1)

    def draw_cells(cells: Row, first_line: float, size: float, title: bool = False) -> None:
        x = float(MARGIN)
        for column, lines in zip(columns, cells, strict=True):
            for k, line in enumerate(lines):
                draw_text(
                    c,
                    x + column.width / 2 if column.centered else x + 7,
                    first_line - k * LEADING,
                    line,
                    size,
                    title or column.bold,
                    colors.white if title else INK,
                    "center" if column.centered else "left",
                )
            x += column.width

    draw_cells([[column.title] for column in columns], FIRST_ROW + 8, 10, title=True)
    y = FIRST_ROW
    for index, row in enumerate(rows):
        height = row_height(row, spacing)
        y -= height
        if index % 2 == 0:
            c.setFillColor(PALE)
            c.rect(MARGIN, y, WIDTH - 2 * MARGIN, height, stroke=0, fill=1)
        draw_cells(row, y + height - spacing / 2 - 3.7, TEXT)
    c.setStrokeColor(LINE)
    c.setLineWidth(0.5)
    c.line(MARGIN, y, WIDTH - MARGIN, y)
    for index, note in enumerate(notes):
        draw_text(c, MARGIN, y - 18 - index * 14, note, 9.5)


def draw_page_number(c: canvas.Canvas, page: int, pages: int) -> None:
    if pages > 1:
        label = f"Page {page} of {pages}"
        draw_text(c, WIDTH - MARGIN, 22, label, 8, color=MUTED, align="right")


def seat_notes(room: Room) -> list[str]:
    row, last = min(3, room.rows), column_label(room.columns - 1)
    seat = column_label(min(1, room.columns - 1))
    letters = f"{column_label(0)} to {last}" if room.columns > 1 else last
    return [
        f"Seat {row}{seat} is in row {row}, place {seat}. Row 1 is closest to the board.",
        f"Facing the board, places run from left to right: {letters}.",
    ]


def door_people(config: Config, people: list[Assignment]) -> list[Assignment]:
    return sorted(people, key=lambda a: sort_key(a.student, config.sort_order))


def door_lists(
    config: Config, grouped: list[list[Assignment]], ids: Mapping[str, str]
) -> tuple[bytes, dict[str, int]]:
    """One list per room, each starting on a new page. Returns the pages per room."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f"{config.course} {config.exam_title} - Door Lists")
    c.setAuthor(config.course)
    columns = door_columns(ids)
    counts = {}
    for index, (room, people) in enumerate(zip(config.rooms, grouped, strict=True)):
        c.bookmarkPage(f"room-{index}")
        c.addOutlineEntry(room.name, f"room-{index}")
        spacing, pages = arrange(columns, door_people(config, people))
        for number, rows in enumerate(pages, 1):
            draw_page(c, config, room.name, columns, rows, spacing, seat_notes(room))
            draw_page_number(c, number, len(pages))
            c.showPage()
        counts[room.name] = len(pages)
    c.save()
    return buffer.getvalue(), counts


FIND_ROOM = "Find your room"


def finder_heading(rows: list[Row], pages: int) -> str:
    """Name the surnames on each sheet, so people walk to the right one."""
    first, last = rows[0][0][0][0], rows[-1][0][0][0]
    if pages == 1:
        return FIND_ROOM
    return f"{FIND_ROOM}: {first if first == last else f'{first} - {last}'}"


def room_finder(
    config: Config, assignments: list[Assignment], ids: Mapping[str, str]
) -> tuple[bytes, int]:
    """One list of all students across the rooms, for a notice board."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f"{config.course} {config.exam_title} - Room Finder")
    c.setAuthor(config.course)
    columns = finder_columns(config, ids)
    spacing, pages = arrange(columns, door_people(config, assignments))
    notes = [
        "Find your surname to see your room and seat. A list is also posted at every room.",
        "Row 1 is closest to the board. Facing the board, places run from left to right.",
    ]
    for number, rows in enumerate(pages, 1):
        draw_page(c, config, finder_heading(rows, len(pages)), columns, rows, spacing, notes)
        draw_page_number(c, number, len(pages))
        c.showPage()
    c.save()
    return buffer.getvalue(), len(pages)
