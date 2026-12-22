"""Fonts, colours, and text helpers shared by every PDF."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from ..models import Config

FONTS = Path(__file__).resolve().parents[1] / "fonts"
INK = colors.HexColor("#19212D")
MUTED = colors.HexColor("#525A66")
LINE = colors.HexColor("#7F8790")
PALE = colors.HexColor("#F0F1F3")
HATCH = colors.HexColor("#C3C8CF")
MONTHS = (
    "",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


@lru_cache(maxsize=1)
def register_fonts() -> None:
    for name, file in (("Exam", "NotoSans-Regular.ttf"), ("Exam-Bold", "NotoSans-Bold.ttf")):
        path = FONTS / file
        if not path.is_file():
            raise ValueError(f"Missing bundled font: {path}")
        pdfmetrics.registerFont(TTFont(name, str(path)))


def require_letters(value: str, what: str) -> None:
    """Refuse text that would print as empty boxes."""
    register_fonts()
    known = pdfmetrics.getFont("Exam-Bold").face.charToGlyph
    missing = sorted({char for char in value if ord(char) not in known and char != " "})
    if missing:
        raise ValueError(
            f"The {what} {value!r} contains characters that the built-in font cannot print: "
            f"{' '.join(missing)}. Write it with Latin, Greek, or Cyrillic letters."
        )


def text_width(value: str, size: float, bold: bool = False) -> float:
    return pdfmetrics.stringWidth(value, "Exam-Bold" if bold else "Exam", size)


def draw_text(
    c: canvas.Canvas,
    x: float,
    y: float,
    value: object,
    size: float = 10,
    bold: bool = False,
    color: colors.Color = INK,
    align: str = "left",
) -> None:
    c.setFont("Exam-Bold" if bold else "Exam", size)
    c.setFillColor(color)
    {"left": c.drawString, "center": c.drawCentredString, "right": c.drawRightString}[align](
        x, y, str(value)
    )


def fit_size(value: str, width: float, size: float, minimum: float, bold: bool = False) -> float:
    while text_width(value, size, bold) > width and size > minimum:
        size = round(size - 0.2, 2)
    if text_width(value, size, bold) > width:
        raise ValueError(f"{value!r} is too long to print on one line. Shorten it.")
    return size


def wrap(
    value: str, width: float, size: float, bold: bool = False, max_lines: int = 2
) -> list[str]:
    lines = []
    current = ""
    for word in value.split():
        if text_width(word, size, bold) > width:
            raise ValueError(f"{word!r} is too long for the space it has on the page.")
        proposed = f"{current} {word}".strip()
        if text_width(proposed, size, bold) > width:
            lines.append(current)
            current = word
        else:
            current = proposed
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        raise ValueError(f"{value!r} needs more than {max_lines} lines.")
    return lines


def exam_title(config: Config) -> str:
    return f"{config.course} - {config.exam_title}"


def date_label(config: Config) -> str:
    value = config.date
    return f"{value.day} {MONTHS[value.month]} {value.year}"
