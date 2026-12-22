"""One landscape seating and attendance page per room, for proctors."""

from __future__ import annotations

import io
from itertools import pairwise
from typing import TypedDict

from reportlab.lib import colors
from reportlab.lib.pagesizes import A2, A3, A4, landscape
from reportlab.pdfgen import canvas

from ..models import Assignment, Config, Room, column_label, seat_code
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

LEFT = 45
AISLE = 18
ROW_GAP = 3


class Geometry(TypedDict):
    paper: str
    width: float
    height: float
    seat_width: float
    seat_height: float
    top: float


def geometry(room: Room, assignments: list[Assignment]) -> Geometry:
    """Select a readable sheet size; never silently shrink a dense grid."""
    sizes = {"A4": landscape(A4), "A3": landscape(A3), "A2": landscape(A2)}
    options = sizes if room.paper_size == "auto" else {room.paper_size: sizes[room.paper_size]}
    last_problem = ""
    for paper, (w, h) in options.items():
        seat_w = (w - LEFT - 24 - len(room.aisles_after) * AISLE) / room.columns
        seat_h = min(90, (h - 198 - (room.rows - 1) * ROW_GAP) / room.rows)
        if seat_w < 110 or seat_h < 54:
            last_problem = "Seat boxes would be too small for names and signatures."
            continue
        try:
            for item in assignments:
                wrap(item.student.full_name, seat_w - 12, 9.4, True)
                header = text_width(item.seat, 8.5, True) + text_width(item.student.student_id, 8)
                if header + 20 > seat_w:
                    raise ValueError("Seat code and student ID do not fit in a seat box.")
        except ValueError as error:
            last_problem = str(error)
            continue
        return {
            "paper": paper,
            "width": w,
            "height": h,
            "seat_width": seat_w,
            "seat_height": seat_h,
            "top": h - 118,
        }
    raise ValueError(
        f"{room.name}: no readable {room.paper_size} seating layout. {last_problem} "
        "Use paper_size 'auto', a smaller grid, or split the room into smaller plans."
    )


def seat_x(room: Room, seat_width: float, col: int) -> float:
    return LEFT + col * seat_width + room.block(col) * AISLE


def draw_header(
    c: canvas.Canvas, config: Config, room: Room, w: float, h: float, count: int
) -> None:
    room_size = fit_size(room.name, w * 0.3, 26, 14, True)
    title = exam_title(config)
    title_size = fit_size(title, w - 75 - text_width(room.name, room_size, True), 16, 11, True)
    draw_text(c, 24, h - 29, title, title_size, True)
    draw_text(c, 24, h - 47, "SEATING PLAN AND ATTENDANCE", 10, True, MUTED)
    draw_text(c, w - 24, h - 31, room.name, room_size, True, align="right")
    draw_text(c, 24, h - 66, f"Date: {date_label(config)}", 10)
    draw_text(c, 235, h - 66, f"Time: {config.time:%H:%M}", 10)
    draw_text(c, w - 24, h - 66, f"Student count: {count}", 10, align="right")
    c.setStrokeColor(LINE)
    c.setLineWidth(0.5)
    c.line(24, h - 76, w - 24, h - 76)
    c.setFillColor(PALE)
    c.setStrokeColor(INK)
    board_w = min(250, w * 0.4)
    c.roundRect((w - board_w) / 2, h - 99, board_w, 23, 2, stroke=1, fill=1)
    draw_text(c, w / 2, h - 92, "BOARD / FRONT", 11, True, align="center")


def draw_footer(c: canvas.Canvas, config: Config, room: Room, w: float) -> None:
    last = column_label(room.columns - 1)
    note = f"Row 1 is nearest the board. Facing the board, A-{last} run left to right."
    draw_text(c, LEFT, 67, note, 8.2, color=MUTED)
    draw_text(c, 24, 47, "Students present: ________     Students absent: ________", 9)
    draw_text(
        c,
        24,
        28,
        "Proctor Name: ____________________________________     Signature: __________________________",
        9,
    )
    draw_text(c, w - 24, 13, f"{room.name} / {config.course}", 7.5, color=MUTED, align="right")


def draw_occupant(
    c: canvas.Canvas, item: Assignment, x: float, y: float, sw: float, sh: float
) -> None:
    draw_text(c, x + 6, y + sh - 10, item.seat, 8.5, True)
    draw_text(c, x + sw - 6, y + sh - 10, item.student.student_id, 8, color=MUTED, align="right")
    for i, line in enumerate(wrap(item.student.full_name, sw - 12, 9.4, True)):
        draw_text(c, x + sw / 2, y + sh - 23 - i * 10.5, line, 9.4, True, align="center")
    draw_text(c, x + 6, y + 7, "Signature:", 6.8, color=MUTED)
    c.setLineWidth(0.35)
    c.line(x + 41, y + 6, x + sw - 7, y + 6)


def seating_page(
    c: canvas.Canvas, config: Config, room: Room, assignments: list[Assignment]
) -> Geometry:
    g = geometry(room, assignments)
    w, h, sw, sh = g["width"], g["height"], g["seat_width"], g["seat_height"]
    c.setPageSize((w, h))
    draw_header(c, config, room, w, h, len(assignments))
    occupied = {a.seat: a for a in assignments}
    for col in range(room.columns):
        draw_text(
            c, seat_x(room, sw, col) + sw / 2, h - 109, column_label(col), 10, True, align="center"
        )
    for row in range(1, room.rows + 1):
        y = g["top"] - (row - 1) * (sh + ROW_GAP) - sh
        draw_text(c, 29, y + sh / 2 - 4, row, 10, True, align="center")
        for col in range(room.columns):
            x = seat_x(room, sw, col)
            c.setFillColor(colors.white)
            c.setStrokeColor(LINE)
            c.setLineWidth(0.45)
            c.rect(x, y, sw, sh, stroke=1, fill=1)
            item = occupied.get(seat_code(row, col))
            if item is not None:  # Unoccupied and blocked seats are both left blank.
                draw_occupant(c, item, x, y, sw, sh)
        for left, right in pairwise((0, *room.aisles_after, room.columns)):
            c.setStrokeColor(INK)
            c.setLineWidth(0.75)
            c.rect(seat_x(room, sw, left), y, (right - left) * sw, sh, stroke=1, fill=0)
    draw_footer(c, config, room, w)
    c.showPage()
    return g


def seating_plans(config: Config, grouped: list[list[Assignment]]) -> tuple[bytes, dict[str, str]]:
    """Return the PDF and the paper size chosen for each room."""
    for room, people in zip(config.rooms, grouped, strict=True):
        geometry(room, people)  # Preflight all room grids before drawing anything.
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer)
    c.setTitle(f"{config.course} {config.exam_title} - Seating Plans")
    c.setAuthor(config.course)
    papers = {
        room.name: seating_page(c, config, room, people)["paper"]
        for room, people in zip(config.rooms, grouped, strict=True)
    }
    c.save()
    return buffer.getvalue(), papers
