"""Find everything that cannot be printed before anything is drawn."""

from __future__ import annotations

from dataclasses import dataclass

from ..models import Assignment, Config
from . import lists, seating_plan
from .drawing import require_letters


@dataclass(frozen=True)
class PrintPlan:
    papers: dict[str, str]  # Seating plan paper size of every room.
    door_pages: dict[str, int]


def by_room(config: Config, assignments: list[Assignment]) -> list[list[Assignment]]:
    grouped: dict[str, list[Assignment]] = {room.name: [] for room in config.rooms}
    for item in assignments:
        grouped[item.room].append(item)
    return list(grouped.values())


def check_printable(config: Config, assignments: list[Assignment]) -> PrintPlan:
    """Run the same layout code as the real pages, so both always agree."""
    require_letters(config.course, "course name")
    require_letters(config.exam_title, "exam title")
    for item in assignments:
        require_letters(item.student.full_name, "name")
    ids = lists.posted_ids(config, [a.student for a in assignments])
    papers, door_pages = {}, {}
    for room, people in zip(config.rooms, by_room(config, assignments), strict=True):
        require_letters(room.name, "room name")
        page = seating_plan.plan_layout(room, people)
        seating_plan.heading_sizes(config, room, page.width)
        lists.fit_heading(config, room.name)
        papers[room.name] = page.paper
        door_pages[room.name] = len(lists.arrange(lists.door_columns(ids), people)[1])
    lists.fit_heading(config, f"{lists.FIND_ROOM}: W - W")
    lists.arrange(lists.finder_columns(config, ids), assignments)
    return PrintPlan(papers, door_pages)
