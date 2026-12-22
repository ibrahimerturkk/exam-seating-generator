"""One landscape seating and attendance page per room, for proctors."""

from __future__ import annotations

import io
from itertools import pairwise
from typing import NamedTuple

from reportlab.lib.pagesizes import A2, A3, A4, landscape
from reportlab.pdfgen import canvas

from ..models import Assignment, Config, Room, column_label, parse_seat, seat_code
from .drawing import (
    HATCH,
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

PAPERS = {"A4": landscape(A4), "A3": landscape(A3), "A2": landscape(A2)}
LEFT, RIGHT = 45, 24
TOP, BOTTOM = 99, 80  # Kept free for the heading and for attendance.
AISLE, ROW_GAP = 18, 3
MIN_WIDTH = 92  # Leaves room for a signature.
LABELLED_WIDTH = 110  # Narrower boxes leave out the label and use the whole width to sign.
ONE_LINE, TWO_LINES = 47, 54  # Lowest seat boxes for names on one or two lines.
NAME, SMALLEST_NAME, NAME_LEADING = 9.4, 7.8, 10.5


class Layout(NamedTuple):
    paper: str
    width: float
    height: float
    seat_width: float
    seat_height: float


def name_lines(name: str, width: float, height: float) -> tuple[list[str], float]:
    """Prefer one line at a readable size, then two lines where the box is tall enough."""
    if text_width(name, SMALLEST_NAME, True) <= width:
        return [name], fit_size(name, width, NAME, SMALLEST_NAME, True)
    if height < TWO_LINES:
        raise ValueError(f"{name!r} needs two lines, but the rows are too close together.")
    return wrap(name, width, NAME, True), NAME


def plan_layout(room: Room, assignments: list[Assignment]) -> Layout:
    """Pick the smallest readable sheet; never silently shrink a dense grid."""
    sizes = PAPERS if room.paper_size == "auto" else {room.paper_size: PAPERS[room.paper_size]}
    problem = ""
    for paper, (width, height) in sizes.items():
        seat_width = (width - LEFT - RIGHT - len(room.aisles_after) * AISLE) / room.columns
        seat_height = min(90, (height - TOP - BOTTOM - (room.rows - 1) * ROW_GAP) / room.rows)
        if seat_width < MIN_WIDTH or seat_height < ONE_LINE:
            problem = "Seat boxes would be too small for names and signatures."
            continue
        try:
            for item in assignments:
                name_lines(item.student.full_name, seat_width - 12, seat_height)
                code = text_width(item.seat, 8.5, True) + text_width(item.student.student_id, 8)
                if code + 20 > seat_width:
                    raise ValueError(f"ID {item.student.student_id} does not fit in a seat box.")
        except ValueError as error:
            problem = str(error)
            continue
        return Layout(paper, width, height, seat_width, seat_height)
    larger = "" if room.paper_size == "auto" else "set paper_size to 'auto', "
    raise ValueError(
        f"{room.name}: no readable {room.paper_size} seating plan. {problem} "
        f"To fix this, {larger}use a smaller grid, or split the room into two plans."
    )


def heading_sizes(config: Config, room: Room, width: float) -> tuple[float, float]:
    room_size = fit_size(room.name, width * 0.35, 26, 12, True)
    available = width - 66 - text_width(room.name, room_size, True)
    return fit_size(exam_title(config), available, 16, 8.5, True), room_size


def seat_x(room: Room, seat_width: float, col: int) -> float:
    return LEFT + col * seat_width + room.block(col) * AISLE


def draw_heading(c: canvas.Canvas, config: Config, room: Room, page: Layout, count: int) -> None:
    width, height = page.width, page.height
    title_size, room_size = heading_sizes(config, room, width)
    draw_text(c, 24, height - 30, exam_title(config), title_size, True)
    draw_text(c, width - 24, height - 33, room.name, room_size, True, align="right")
    when = f"Date: {date_label(config)}     Time: {config.time:%H:%M}"
    draw_text(c, 24, height - 49, "SEATING PLAN AND ATTENDANCE", 9, True, MUTED)
    draw_text(
        c, 24 + text_width("SEATING PLAN AND ATTENDANCE", 9, True) + 22, height - 49, when, 10
    )
    draw_text(c, width - 24, height - 49, f"Student count: {count}", 10, align="right")
    c.setFillColor(PALE)
    c.setStrokeColor(INK)
    c.setLineWidth(0.5)
    board = min(250, width * 0.4)
    c.roundRect((width - board) / 2, height - 79, board, 21, 2, stroke=1, fill=1)
    draw_text(c, width / 2, height - 72.5, "BOARD / FRONT", 10.5, True, align="center")


def draw_footer(c: canvas.Canvas, config: Config, room: Room, page: Layout) -> None:
    letters = f"A to {column_label(room.columns - 1)}" if room.columns > 1 else "A"
    note = f"Row 1 is nearest the board. Facing the board, places run left to right: {letters}."
    if page.seat_width < LABELLED_WIDTH:
        note += " Students sign on the line in their place."
    if room.blocked_seats:
        note += " Hatched places are not in use."
    draw_text(c, LEFT, 67, note, 8.2, color=MUTED)
    draw_text(c, 24, 47, "Students present: ________     Students absent: ________", 9)
    signature = f"Proctor Name: {'_' * 36}     Signature: {'_' * 26}"
    draw_text(c, 24, 28, signature, 9)
    draw_text(c, page.width - 24, 13, f"{room.name} / {config.course}", 7.5, False, MUTED, "right")


def draw_blocked(c: canvas.Canvas, x: float, y: float, width: float, height: float) -> None:
    c.saveState()
    outline = c.beginPath()
    outline.rect(x, y, width, height)
    c.clipPath(outline, stroke=0, fill=0)
    c.setStrokeColor(HATCH)
    c.setLineWidth(0.5)
    offset = -height
    while offset < width:
        c.line(x + offset, y, x + offset + height, y + height)
        offset += 7
    c.restoreState()


def draw_occupant(
    c: canvas.Canvas, item: Assignment, x: float, y: float, width: float, height: float
) -> None:
    draw_text(c, x + 6, y + height - 11, item.seat, 8.5, True)
    draw_text(c, x + width - 6, y + height - 11, item.student.student_id, 8, False, MUTED, "right")
    lines, size = name_lines(item.student.full_name, width - 12, height)
    for i, line in enumerate(lines):
        baseline = y + height - 23.5 - i * NAME_LEADING
        draw_text(c, x + width / 2, baseline, line, size, True, align="center")
    start = 7
    if width >= LABELLED_WIDTH:
        draw_text(c, x + 6, y + 6, "Signature:", 6.8, color=MUTED)
        start = 41
    c.setStrokeColor(LINE)
    c.setLineWidth(0.35)
    c.line(x + start, y + 5, x + width - 7, y + 5)


def draw_plan(c: canvas.Canvas, config: Config, room: Room, assignments: list[Assignment]) -> str:
    page = plan_layout(room, assignments)
    width, height = page.seat_width, page.seat_height
    c.setPageSize((page.width, page.height))
    draw_heading(c, config, room, page, len(assignments))
    occupied = {a.seat: a for a in assignments}
    blocked = {parse_seat(code) for code in room.blocked_seats}
    for col in range(room.columns):
        middle = seat_x(room, width, col) + width / 2
        draw_text(c, middle, page.height - 92, column_label(col), 10, True, align="center")
    for row in range(1, room.rows + 1):
        y = page.height - TOP - (row - 1) * (height + ROW_GAP) - height
        draw_text(c, 29, y + height / 2 - 4, row, 10, True, align="center")
        for col in range(room.columns):
            x, code = seat_x(room, width, col), seat_code(row, col)
            if (row, col) in blocked:
                draw_blocked(c, x, y, width, height)
            c.setStrokeColor(LINE)
            c.setLineWidth(0.45)
            c.rect(x, y, width, height, stroke=1, fill=0)
            if code in occupied:
                draw_occupant(c, occupied[code], x, y, width, height)
            elif (row, col) not in blocked:
                draw_text(c, x + 6, y + height - 11, code, 8.5, color=LINE)
        for left, right in pairwise((0, *room.aisles_after, room.columns)):
            c.setStrokeColor(INK)
            c.setLineWidth(0.75)
            c.rect(seat_x(room, width, left), y, (right - left) * width, height, stroke=1, fill=0)
    draw_footer(c, config, room, page)
    c.showPage()
    return page.paper


def seating_plans(config: Config, grouped: list[list[Assignment]]) -> tuple[bytes, dict[str, str]]:
    """Return the PDF and the paper size chosen for each room."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer)
    c.setTitle(f"{config.course} {config.exam_title} - Seating Plans")
    c.setAuthor(config.course)
    papers = {
        room.name: draw_plan(c, config, room, people)
        for room, people in zip(config.rooms, grouped, strict=True)
    }
    c.save()
    return buffer.getvalue(), papers
