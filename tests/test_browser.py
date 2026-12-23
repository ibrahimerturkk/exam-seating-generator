"""Use the editor in a real browser, the way an assistant would before an exam.

These tests skip where no browser is installed. REQUIRE_BROWSER=1 makes that an error.
"""

import csv
import io
import json
import os
import re
import threading
from collections.abc import Iterator
from pathlib import Path
from zipfile import ZipFile

import pytest

from exam_seating_generator.web import api
from exam_seating_generator.web.server import EditorHandler, EditorServer

REQUIRED = os.environ.get("REQUIRE_BROWSER") == "1"
if not REQUIRED:
    pytest.importorskip("playwright", reason="The browser tests need Playwright.")

from playwright.sync_api import (  # noqa: E402
    Browser,
    Error,
    Locator,
    Page,
    expect,
    sync_playwright,
)

SURNAMES = ("Öztürk", "Çelik", "Şahin", "İnce", "Işık", "Güneş", "Kaya")
ROOMS = ("EE03", "EE04", "EE05")
READY = "81 students in 3 rooms. Everyone has a seat."
AUDIT = (Path(__file__).parent / "js/audit.js").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Error:
            if REQUIRED:
                raise
            pytest.skip("Install a browser with: uv run playwright install --only-shell chromium")
        yield browser
        browser.close()


@pytest.fixture
def page(
    browser: Browser, editor_server: EditorServer, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Page]:
    monkeypatch.setattr(api, "nearby_paths", lambda: [])  # Never offer a real student list.
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()
    crashes: list[str] = []
    page.on("pageerror", lambda error: crashes.append(str(error)))
    page.goto(f"http://127.0.0.1:{editor_server.server_port}")
    yield page
    context.close()
    assert not crashes


def student_list(first: int = 1, last: int = 81) -> bytes:
    """Made-up students in the format and encoding that Turkish Excel writes."""
    rows = [
        f"9000{i:04};Ad{i};{SURNAMES[i % len(SURNAMES)]};{i % 2 + 1}"
        for i in range(first, last + 1)
    ]
    return "\r\n".join(["Öğrenci No;Ad;Soyad;Şube", *rows]).encode("cp1254")


def upload(page: Page, field: str, name: str, content: bytes) -> None:
    page.locator(field).set_input_files({"name": name, "mimeType": "text/plain", "buffer": content})


def button(page: Page | Locator, name: str) -> Locator:
    return page.get_by_role("button", name=name, exact=True)


def status(page: Page) -> Locator:
    return page.locator("#status")


def message(page: Page) -> Locator:
    return page.locator("#toasts")


def seat(page: Page, code: str) -> Locator:
    return page.locator("#grid").get_by_role("button", name=re.compile(rf"^{code}, "))


def seated(page: Page) -> dict[str, str]:
    """Who sits in the room on screen: seat code -> surname, given name, and section."""
    expect(page.locator("#grid")).to_have_attribute("aria-busy", "false")
    labels = page.locator(".person.taken").evaluate_all(
        "seats => seats.map(seat => seat.getAttribute('aria-label'))"
    )
    return {label.split(", ")[0]: ", ".join(label.split(", ")[1:4]) for label in labels}


def everyone(page: Page) -> dict[str, str]:
    places = {}
    for room in reversed(ROOMS):  # This ends with the first room on screen.
        button(page, room).click()
        places.update({who: f"{room} {code}" for code, who in seated(page).items()})
    return places


def choose_rooms(page: Page) -> None:
    button(page, "Library").click()
    for name in ROOMS:
        page.get_by_role("dialog").get_by_label(name).check()
    button(page, "Use these rooms").click()


def plan_exam(page: Page) -> None:
    page.get_by_label("Course").fill("MATH 101")
    upload(page, "#roster-file", "liste.csv", student_list())
    choose_rooms(page)
    expect(status(page)).to_have_text(READY)


def generate(page: Page) -> Locator:
    button(page, "Generate PDFs").click()
    dialog = page.get_by_role("dialog", name="Your exam package is ready")
    expect(dialog).to_be_visible(timeout=20_000)
    return dialog


def test_from_a_student_list_to_a_printed_package(page: Page, tmp_path: Path) -> None:
    expect(status(page)).to_have_text("Enter the course name.")
    button(page, "Go to field").click()
    page.keyboard.type("MATH 101")
    expect(status(page)).to_have_text("Load your student list to see who sits where.")
    upload(page, "#roster-file", "liste.csv", student_list())
    expect(page.locator("#roster-notes")).to_contain_text("saved as Windows-1254")
    expect(page.locator("#roster-summary")).to_contain_text("Section 1: 40 · Section 2: 41")
    expect(status(page)).to_contain_text("81 students, but only 30 seats.")
    choose_rooms(page)
    expect(status(page)).to_have_text(READY)
    planned = everyone(page)
    assert len(planned) == 81

    dialog = generate(page)
    for name in ("Seating plans", "Door lists", "Room finder"):
        link = dialog.get_by_role("link", name=f"Open {name}")
        expect(link).to_have_attribute("href", re.compile(r"^/downloads/.+\.pdf\?view$"))
    with page.expect_download() as download:
        dialog.get_by_role("link", name="Download all (ZIP)").click()
    download.value.save_as(tmp_path / "exam.zip")
    with ZipFile(tmp_path / "exam.zip") as archive:
        saved = archive.read("MATH101_Assignments.csv").decode("utf-8-sig")
    assert planned == {
        f"{row['surname']}, {row['given_name']}, Section {row['section']}": f"{row['room']} {row['seat']}"
        for row in csv.DictReader(io.StringIO(saved))
    }


def test_two_students_trade_places_and_keep_them(page: Page) -> None:
    plan_exam(page)
    before = everyone(page)
    first, second = seated(page)["1A"], seated(page)["2C"]
    seat(page, "1A").click()
    expect(page.locator("#picked")).to_contain_text("sits in EE03 1A")
    seat(page, "2C").click()
    expect(message(page)).to_contain_text("is now in EE03 1A")
    after = everyone(page)
    assert {who for who in before if before[who] != after[who]} == {first, second}

    button(page, "Reshuffle").click()
    expect(message(page)).to_contain_text("Pinned students stay where they are.")
    shuffled = everyone(page)
    assert (shuffled[first], shuffled[second]) == ("EE03 2C", "EE03 1A")
    assert sum(shuffled[who] != after[who] for who in after) > 40
    page.locator("#undo").click()
    assert everyone(page) == after
    page.locator("#undo").click()
    assert everyone(page) == before


def test_a_message_disappears_when_its_undo_would_be_wrong(page: Page) -> None:
    plan_exam(page)
    button(page, "Reshuffle").click()
    expect(button(message(page), "Undo")).to_be_visible()
    page.get_by_label("Students in EE03").fill("26")
    page.keyboard.press("Tab")
    expect(message(page)).to_be_empty()
    page.get_by_label("Students in EE03").fill("99")
    page.keyboard.press("Tab")
    expect(message(page)).to_have_text("EE03 has only 42 seats, so its count is 42 now.")


def test_published_seats_survive_a_reload_and_a_late_student(page: Page, tmp_path: Path) -> None:
    plan_exam(page)
    before = everyone(page)
    button(generate(page), "Keep these seats").click()
    with page.expect_download() as download:
        button(message(page), "Save it").click()
    download.value.save_as(tmp_path / "seats.csv")
    button(page, "Show files").click()  # Nobody moved, so the same files are still right.
    expect(button(page.get_by_role("dialog"), "Seats are kept")).to_be_disabled()

    page.reload()
    upload(page, "#roster-file", "liste.csv", student_list(first=2, last=82))
    expect(status(page)).to_contain_text("This exam keeps the seats in MATH101_Assignments.csv.")
    page.locator("#published-file").set_input_files(tmp_path / "seats.csv")
    expect(status(page)).to_have_text(
        "81 students in 3 rooms. 80 students keep their seat, 1 added, 1 removed."
    )
    after = everyone(page)
    assert len(before.items() & after.items()) == 80
    expect(generate(page).locator("#files-changes")).to_contain_text("Print again: EE0")


def test_wrong_counts_are_explained_and_fixed(page: Page) -> None:
    plan_exam(page)
    page.get_by_label("Students in EE05").fill("20")
    page.keyboard.press("Tab")
    expect(status(page)).to_have_text("81 students, 74 planned: 7 without a seat.")
    button(page, "Generate PDFs").click(force=True)  # It only points at the way out now.
    expect(button(page, "Fit to the rooms")).to_be_focused()
    page.keyboard.press("Enter")
    expect(status(page)).to_have_text(READY)


def test_the_layout_changes_by_whole_lines_and_warns_about_losses(page: Page) -> None:
    plan_exam(page)
    heading = page.locator("#canvas-heading")
    button(page, "Layout").click()
    button(page, "Block column B").click()
    expect(heading).to_contain_text("27 of 35 seats")
    button(page, "Block row 1").click()
    expect(heading).to_contain_text("27 of 30 seats")
    button(page, "Unblock row 1").click()
    expect(heading).to_contain_text("27 of 36 seats")  # Seat 1B is free again as well.
    page.get_by_label("Rows", exact=True).fill("2")
    page.keyboard.press("Tab")
    expect(message(page)).to_contain_text("EE03 has only 11 seats now, so its count was lowered.")
    expect(status(page)).to_have_text("81 students, 65 planned: 16 without a seat.")
    button(message(page), "Undo").click()
    expect(status(page)).to_have_text(READY)
    page.get_by_label("Rows", exact=True).fill("0")
    page.keyboard.press("Tab")
    expect(page.locator("#room-error")).to_have_text("Rows must be a whole number from 1 to 100.")
    expect(page.get_by_label("Rows", exact=True)).to_have_value("7")
    page.get_by_label("Room name").fill("EE04")
    page.keyboard.press("Tab")
    expect(page.locator("#room-error")).to_have_text("Another room is already called EE04.")
    expect(page.get_by_label("Room name")).to_have_value("EE03")
    button(page, "EE05").click()
    expect(page.locator("#room-error")).to_be_hidden()


def test_sections_stay_apart_and_pins_in_the_way_are_named(page: Page) -> None:
    plan_exam(page)
    room = seated(page)
    for section in ("1", "2"):
        code = next(code for code, who in room.items() if who.endswith(f"Section {section}"))
        seat(page, code).click()
        button(page, "Pin here").click()
        expect(message(page)).to_contain_text(f"stays in EE03 {code}")
    page.get_by_label("Sections").select_option("separate_rooms")
    expect(status(page)).to_contain_text("Cannot keep sections separate with these room counts")
    button(page, "Fit to the rooms").click()
    expect(status(page)).to_have_text(
        re.compile(
            r"^.+, Ad\d+ \(9000\d{4}\) is pinned to EE03, but another section uses that room"
        )
    )
    button(page, "Remove this pin").click()
    expect(status(page)).to_have_text(READY)
    assert len({who.split(", ")[2] for who in seated(page).values()}) == 1


def test_setups_save_and_open_again(page: Page, tmp_path: Path) -> None:
    button(page, "Save…").click()
    expect(message(page)).to_contain_text("Enter the course name first.")
    expect(page.get_by_label("Course")).to_be_focused()
    plan_exam(page)
    seat(page, "1A").click()
    seat(page, "2C").click()
    before = everyone(page)
    button(page, "Save…").click()
    with page.expect_download() as download:
        button(page, "Save file").click()
    setup = tmp_path / "exam.toml"
    download.value.save_as(setup)
    assert "Öztürk" not in setup.read_text(encoding="utf-8")

    page.evaluate("localStorage.clear()")
    page.reload()
    page.locator("#open-file").set_input_files(setup)
    expect(message(page)).to_have_text("exam.toml is open. Now load its student list, liste.csv.")
    upload(page, "#roster-file", "liste.csv", student_list())
    expect(status(page)).to_have_text(READY)
    assert everyone(page) == before
    upload(page, "#open-file", "broken.toml", b"course = ")
    expect(message(page)).to_contain_text("broken.toml is not valid TOML.")
    expect(status(page)).to_have_text(READY)


def test_the_library_remembers_rooms(page: Page, tmp_path: Path) -> None:
    button(page, "Layout").click()
    page.get_by_label("Room name").fill("Lab 3")
    page.keyboard.press("Tab")
    button(page, "Library").click()
    dialog = page.get_by_role("dialog", name="Room library")
    button(dialog, "Add this exam's rooms").click()
    with page.expect_download() as download:
        button(dialog, "Save to a file").click()
    download.value.save_as(tmp_path / "rooms.json")
    rooms = json.loads((tmp_path / "rooms.json").read_text(encoding="utf-8"))["rooms"]
    assert [room["name"] for room in rooms] == [*ROOMS, "Lab 3"]

    page.evaluate("localStorage.clear()")
    page.reload()
    button(page, "Library").click()
    page.locator("#library-file").set_input_files(tmp_path / "rooms.json")
    dialog.get_by_label("Lab 3").check()
    dialog.get_by_label("EE04").check()
    button(dialog, "Use these rooms").click()
    expect(page.locator(".room-name")).to_have_text(["EE04", "Lab 3"])


def test_damaged_storage_does_not_stop_the_page(page: Page) -> None:
    for stored in ("[null]", '[{"name": "Lab"}]', '{"rooms": [{}]}', "not JSON"):
        page.evaluate(
            """stored => ["exam-room-library-v1", "exam-room-planner-v2"]
                .forEach(key => localStorage.setItem(key, stored))""",
            stored,
        )
        page.reload()
        expect(status(page)).to_have_text("Enter the course name.")
        button(page, "Library").click()
        expect(page.locator("#library-rooms li")).to_have_count(len(ROOMS))


def test_the_grid_works_with_the_keyboard(page: Page) -> None:
    plan_exam(page)
    room = seated(page)
    seat(page, "1A").focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowDown")
    expect(seat(page, "2B")).to_be_focused()
    page.keyboard.press("Enter")
    page.keyboard.press("End")
    page.keyboard.press("Enter")
    expect(message(page)).to_contain_text("is now in EE03 2F")
    assert (seated(page)["2F"], seated(page)["2B"]) == (room["2B"], room["2F"])
    expect(seat(page, "2F")).to_be_focused()
    page.keyboard.press("ControlOrMeta+z")
    expect(message(page)).to_have_text("Undone: trading two seats.")
    assert seated(page) == room
    page.keyboard.press("Enter")
    expect(page.locator("#picked")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#picked")).to_be_hidden()


def test_a_stopped_editor_is_explained_and_recovers(
    page: Page, editor_server: EditorServer
) -> None:
    plan_exam(page)
    editor_server.shutdown()
    editor_server.server_close()
    button(page, "Reshuffle").click()
    expect(status(page)).to_contain_text("The editor has stopped. Start it again")
    address = ("127.0.0.1", editor_server.server_port)
    with EditorServer(address, EditorHandler) as restarted:
        threading.Thread(target=restarted.serve_forever, daemon=True).start()
        button(page, "Try again").click()
        expect(status(page)).to_have_text(READY)
        restarted.shutdown()


def test_files_dropped_beside_their_box_do_not_replace_the_page(page: Page) -> None:
    refused = page.evaluate(
        """() => ["main", "#roster-file"].map(place => {
            const options = { bubbles: true, cancelable: true, dataTransfer: new DataTransfer() };
            return !document.querySelector(place).dispatchEvent(new DragEvent("drop", options));
        })"""
    )
    assert refused == [True, False]


@pytest.mark.parametrize("width", [1440, 1000, 390])
def test_everything_is_readable_named_and_in_its_place(page: Page, width: int) -> None:
    def audit(dialog: str = "") -> None:
        if dialog:
            expect(page.get_by_role("dialog", name=dialog)).to_be_visible()
        assert page.evaluate(AUDIT) == []

    page.set_viewport_size({"width": width, "height": 900})
    audit()
    plan_exam(page)
    seat(page, "1A").click()
    audit()
    button(page, "Pin here").click()
    button(page, "Layout").click()
    button(page, "Block column B").click()
    audit()
    page.get_by_label("Students in EE05").fill("20")
    page.keyboard.press("Tab")
    expect(status(page)).to_contain_text("without a seat")
    audit()
    button(page, "Fit to the rooms").click()
    expect(status(page)).to_have_text(READY)
    button(page, "Library").click()
    audit("Room library")
    page.keyboard.press("Escape")
    button(page, "Save…").click()
    audit("Save this exam setup")
    page.keyboard.press("Escape")
    generate(page)
    audit("Your exam package is ready")
