"""Portrait lists that are posted for students."""

from __future__ import annotations

import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from ..models import Assignment, Config, Room, column_label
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
    wrap,
)


def door_list(c: canvas.Canvas, config: Config, room: Room, assignments: list[Assignment]) -> int:
    """Append one room, starting on a new page and repeating its header on overflow."""
    w, h = A4
    margin = 34
    edges = [margin, margin + 147, margin + 314, margin + 441, w - margin]
    people = sorted(assignments, key=lambda a: sort_key(a.student, config.sort_order))
    rows = []
    for item in people:
        values = [item.student.surname, item.student.given_name, item.student.student_id, item.seat]
        lines = [
            wrap(value, edges[j + 1] - edges[j] - 14, 10.5, j == 3, 3)
            for j, value in enumerate(values)
        ]
        rows.append((lines, max(19.7, max(map(len, lines)) * 12 + 7)))
    pages: list[list[tuple[list[list[str]], float]]] = []
    current: list[tuple[list[list[str]], float]] = []
    used = 0.0
    max_height = h - 155 - 26 - 90
    for row in rows:
        if current and used + row[1] > max_height:
            pages.append(current)
            current, used = [], 0.0
        current.append(row)
        used += row[1]
    if current or not pages:
        pages.append(current)
    c.setPageSize(A4)
    for page_index, page_rows in enumerate(pages):
        title = exam_title(config)
        draw_text(c, margin, h - 41, title, fit_size(title, w - 2 * margin, 18, 11, True), True)
        draw_text(
            c, margin, h - 95, room.name, fit_size(room.name, w - 2 * margin, 39, 18, True), True
        )
        draw_text(
            c, margin, h - 125, f"Date: {date_label(config)}     Time: {config.time:%H:%M}", 10.5
        )
        c.setStrokeColor(LINE)
        c.setLineWidth(0.5)
        c.line(margin, h - 138, w - margin, h - 138)
        top = h - 155
        c.setFillColor(INK)
        c.rect(margin, top - 26, w - 2 * margin, 26, stroke=0, fill=1)
        for j, label in enumerate(("Surname", "Given name", "Student ID", "Seat")):
            centered = j >= 2
            x = (edges[j] + edges[j + 1]) / 2 if centered else edges[j] + 7
            draw_text(
                c, x, top - 17, label, 10, True, colors.white, "center" if centered else "left"
            )
        y = top - 26
        for index, (lines, row_height) in enumerate(page_rows):
            y -= row_height
            if index % 2 == 0:
                c.setFillColor(PALE)
                c.rect(margin, y, w - 2 * margin, row_height, stroke=0, fill=1)
            for j, cell_lines in enumerate(lines):
                centered = j >= 2
                x = (edges[j] + edges[j + 1]) / 2 if centered else edges[j] + 7
                for k, line in enumerate(cell_lines):
                    draw_text(
                        c,
                        x,
                        y + row_height - 13 - 12 * k,
                        line,
                        10.5,
                        j == 3,
                        align="center" if centered else "left",
                    )
        c.setStrokeColor(LINE)
        c.line(margin, y, w - margin, y)
        example_row, example_col = min(3, room.rows), min(1, room.columns - 1)
        example = f"{example_row}{column_label(example_col)}"
        letters = (
            ", ".join(column_label(i) for i in range(room.columns))
            if room.columns <= 12
            else f"A to {column_label(room.columns - 1)}"
        )
        draw_text(c, margin, y - 22, "Use the Seat column to find your place.", 9.5)
        draw_text(
            c,
            margin,
            y - 39,
            f"Example: {example} = row {example_row}, seat {column_label(example_col)}. Row 1 is closest to the board.",
            9.5,
        )
        draw_text(
            c, margin, y - 56, f"Facing the board, seats run from left to right: {letters}.", 9.5
        )
        if len(pages) > 1:
            draw_text(
                c,
                w - margin,
                22,
                f"Page {page_index + 1} of {len(pages)}",
                8,
                color=MUTED,
                align="right",
            )
        c.showPage()
    return len(pages)


def door_lists(config: Config, grouped: list[list[Assignment]]) -> tuple[bytes, dict[str, int]]:
    """Return the PDF and the page count for each room."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f"{config.course} {config.exam_title} - Door Lists")
    c.setAuthor(config.course)
    pages = {}
    for index, (room, people) in enumerate(zip(config.rooms, grouped, strict=True)):
        bookmark = f"room-{index}"
        c.bookmarkPage(bookmark)
        c.addOutlineEntry(room.name, bookmark)
        pages[room.name] = door_list(c, config, room, people)
    c.save()
    return buffer.getvalue(), pages
