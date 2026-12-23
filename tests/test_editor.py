"""The editor plans with the same rules as the CLI and saves setups that the CLI can run."""

import base64
import csv
import io
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from typing import Any
from unittest.mock import MagicMock

import pytest

from exam_seating_generator.config import config_from_dict, parse_config
from exam_seating_generator.web import server as web_server
from exam_seating_generator.web.api import api_request, generate_exam
from exam_seating_generator.web.server import STATIC, EditorHandler, EditorServer, main
from tests.test_config import settings

Json = dict[str, Any]


def upload(content: str | bytes, filename: str = "roster.csv") -> dict[str, str]:
    data = content.encode("utf-8") if isinstance(content, str) else content
    return {"data": base64.b64encode(data).decode("ascii"), "filename": filename}


def roster() -> str:
    return "student_id,given_name,surname,section\n001,Çağrı,Öztürk,1\n002,Another,Student,2\n003,Third,Student,2\n"


def editor_settings() -> Json:
    raw = settings()
    raw["course"] = "MATH 101"
    raw["room_defaults"]["student_count"] = 0
    raw["rooms"][1]["student_count"] = 0
    raw["roster_file"] = "students.csv"
    return raw


def counted(first: int, second: int, **changes: Any) -> Json:
    raw = {**editor_settings(), **changes}
    raw["rooms"][0]["student_count"], raw["rooms"][1]["student_count"] = first, second
    return raw


def plan(raw: Json, **body: Any) -> Json:
    return api_request("/api/plan", {"config": raw, "roster": roster(), **body})


def seating(result: Json) -> dict[str, tuple[str, str]]:
    return {
        student["id"]: (room["name"], seat)
        for room in result["rooms"]
        for seat, student in room["seats"].items()
        if student
    }


@pytest.mark.parametrize("policy", ["mixed", "separate_rooms", "keep_together"])
def test_fitted_plans_round_trip_through_the_real_config_parser(policy: str) -> None:
    result = plan({**editor_settings(), "section_policy": policy}, fit=True)
    assert result["problem"] is None
    assert result["students"] == {"total": 3, "active": 3, "planned": 3}
    assert result["sections"] == {"1": 1, "2": 2}
    assert set(seating(result)) == {"001", "002", "003"}
    assert result["filename_prefix"] == "MATH101" and "room_defaults" in result["toml"]
    first, second = (
        parse_config(result[kind], f"exam.{kind}")[0].rooms for kind in ("toml", "json")
    )
    assert first == second
    assert [r.student_count for r in first] == [r["student_count"] for r in result["rooms"]]


def test_the_plan_shows_exactly_what_will_be_printed() -> None:
    raw = counted(1, 2, section_policy="keep_together")
    result = plan(raw)
    assert [(r["name"], r["available"], r["student_count"]) for r in result["rooms"]] == [
        ("A", 12, 1),
        ("B", 12, 2),
    ]
    assert [r["sections"] for r in result["rooms"]] == [{"1": 1}, {"2": 2}]
    assert {(r["paper"], r["door_pages"]) for r in result["rooms"]} == {("A4", 1)}
    student = next(
        s for room in result["rooms"] for s in room["seats"].values() if s["id"] == "001"
    )
    assert (student["surname"], student["given_name"]) == ("Öztürk", "Çağrı")
    exam = generate_exam({"config": raw, "roster": roster()})
    saved = csv.DictReader(io.StringIO(exam.files["MATH101_Assignments.csv"].decode("utf-8-sig")))
    assert seating(result) == {row["student_id"]: (row["room"], row["seat"]) for row in saved}


def test_setups_open_again_with_every_setting() -> None:
    raw = editor_settings()
    raw["excluded_student_ids"] = ["003"]
    raw["rooms"].append(
        {
            "name": 'Türkçe "Room"',
            "rows": 2,
            "columns": 2,
            "aisles_after": [],
            "blocked_seats": ["1A"],
        }
    )
    result = api_request("/api/plan", {"config": raw})
    assert result["problem"] is None and result["sections"] == {}
    for kind in ("toml", "json"):
        opened = api_request("/api/import", upload(result[kind], f"exam.{kind}"))["config"]
        assert opened["excluded_student_ids"] == ["003"]
        assert opened["filename_prefix"] == ""  # It still follows the course name.
        del opened["filename_prefix"]
        assert config_from_dict(opened) == config_from_dict(raw)
    renamed = plan({**raw, "filename_prefix": "Final"})
    opened = api_request("/api/import", upload(renamed["json"], "exam.json"))["config"]
    assert opened["filename_prefix"] == "Final"


def assignments(raw: Json, content: str) -> str:
    exam = generate_exam({"config": raw, "roster": content})
    return exam.files["MATH101_Assignments.csv"].decode("utf-8-sig")


TALL = {"rows": 40, "columns": 4}


@pytest.mark.parametrize(
    ("kind", "raw", "body", "message"),
    [
        ("students", counted(1, 2, excluded_student_ids=["9"]), {}, "not in the student list: 9"),
        ("counts", counted(1, 1), {}, "sum to 2"),
        ("fit", counted(1, 1), {"roster": None, "fit": True}, "Load a student list"),
        ("sections", counted(3, 0, section_policy="separate_rooms"), {}, "Change the counts"),
        ("published_missing", counted(1, 2, reuse_assignments_file="old.csv"), {}, "in old.csv"),
        ("published", counted(1, 2), {"published": "id,room,seat\n9,A,1A\n"}, "Only 0 of 1"),
        ("print", counted(1, 2, room_defaults=TALL, paper_size="A4"), {}, "no readable A4"),
    ],
)
def test_plans_name_the_first_problem_and_still_answer(
    kind: str, raw: Json, body: Json, message: str
) -> None:
    result = plan(raw, **body)
    assert result["problem"]["kind"] == kind and message in result["problem"]["message"]
    assert [room["name"] for room in result["rooms"]] == ["A", "B"]
    assert parse_config(result["toml"], "exam.toml")  # An unfinished setup can be saved.


def test_settings_that_cannot_be_read_have_no_plan() -> None:
    assert plan({})["problem"] == {
        "kind": "settings",
        "message": "Missing configuration setting: course",
    }


def test_auto_fit_explains_when_the_rooms_are_too_small() -> None:
    raw = editor_settings()
    raw["room_defaults"].update(rows=1, columns=1, aisles_after=[])
    problem = plan(raw, fit=True)["problem"]
    assert problem["kind"] == "fit" and "3 students, but only 2 seats" in problem["message"]


def test_unfinished_plans_mark_the_seats_that_will_be_used() -> None:
    unfinished = plan(counted(1, 1))
    assert unfinished["problem"]["kind"] == "counts"
    assert unfinished["students"] == {"total": 3, "active": 3, "planned": 2}
    marked = [room["seats"] for room in unfinished["rooms"]]
    assert [len(seats) for seats in marked] == [1, 1]
    assert all(student is None for seats in marked for student in seats.values())
    finished = plan(counted(1, 2))["rooms"]
    assert set(marked[0]) == set(finished[0]["seats"])
    assert set(marked[1]) <= set(finished[1]["seats"])


def test_published_seats_and_pins_show_in_the_plan() -> None:
    raw = counted(1, 2)
    published = assignments(raw, roster())
    before = seating(plan(raw))
    later = roster().replace("002,Another,Student,2\n", "") + "004,Late,Arrival,1\n"
    result = plan(raw, roster=later, published=published)
    assert result["problem"] is None
    after = seating(result)
    assert after["001"] == before["001"] and after["003"] == before["003"]
    changes = result["changes"]
    assert changes["kept"] == 2 and len(changes["added"]) == len(changes["removed"]) == 1
    notes = {
        student["id"]: student["change"] for r in result["rooms"] for student in r["seats"].values()
    }
    assert notes == {"001": "", "003": "", "004": "added"}
    # A saved setup has to name the newest seats, whatever the loaded file was called.
    assert json.loads(result["json"])["reuse_assignments_file"] == "MATH101_Assignments.csv"

    room, seat = before["001"]
    raw["pinned_seats"] = [{"student_id": "003", "room": room, "seat": seat}]
    pinned = plan(raw)
    assert seating(pinned)["003"] == (room, seat) and seating(pinned)["001"] == before["003"]
    marks = {s["id"]: s["pinned"] for r in pinned["rooms"] for s in r["seats"].values()}
    assert marks == {"001": False, "002": False, "003": True}


def test_a_pin_that_cannot_work_names_its_student() -> None:
    raw = counted(1, 2, section_policy="keep_together")
    raw["pinned_seats"] = [{"student_id": "001", "room": "B", "seat": "1A"}]
    problem = plan(raw)["problem"]
    assert (problem["kind"], problem["student_id"]) == ("pins", "001")
    assert problem["message"].startswith("Öztürk, Çağrı (001) is pinned to B")
    raw["pinned_seats"][0]["student_id"] = "404"
    assert plan(raw)["problem"] == {
        "kind": "pins",
        "message": "Pinned student 404 is not taking this exam. Remove that pin.",
        "student_id": "404",
    }


@pytest.mark.parametrize(
    ("route", "body", "message"),
    [
        ("/api/import", {}, "Choose a TOML or JSON exam setup"),
        ("/api/import", upload("broken", "exam.toml"), "exam.toml is not valid TOML. Expected"),
        ("/api/import", upload("{", "exam.json"), "exam.json is not valid JSON. Expecting"),
        ("/api/import", upload("a,b", "list.csv"), "Cannot open list.csv. Choose a .toml or"),
        ("/api/import", upload("colour = 1", "exam.toml"), "Unknown exam setting"),
        ("/api/published", upload("a,b\n1,2\n", "x.csv"), "x.csv has no student_id, room, and"),
        ("/api/published", upload("id,room,seat\n", "x.csv"), "x.csv does not list any seats"),
        ("/api/unknown", {}, "Unknown"),
        ("/api/plan", {"config": editor_settings(), "roster": 1}, "CSV text"),
    ],
)
def test_invalid_actions_fail_with_explanations(route: str, body: Json, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        api_request(route, body)


def test_published_seats_are_checked_when_they_are_chosen() -> None:
    content = assignments(counted(1, 2), roster())
    result = api_request("/api/published", upload(content.encode("utf-16"), "seats.csv"))
    assert result == {"filename": "seats.csv", "content": content, "seats": 3}


def request(
    server: ThreadingHTTPServer,
    method: str,
    route: str,
    body: str | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as connection:
        connection.request(method, route, body, headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()


def test_every_page_file_is_served_and_nothing_else(editor_server: EditorServer) -> None:
    files = {f"/{path.relative_to(STATIC).as_posix()}" for path in STATIC.rglob("*.*")}
    assert {"/index.html", "/styles.css", "/icon.svg", "/js/views/seating.js"} <= files
    for route in {"/", *files}:
        status, headers, body = request(editor_server, "GET", route)
        assert status == 200 and body
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["Cross-Origin-Resource-Policy"] == "same-origin"
        is_page = route in ("/", "/index.html")
        assert ("frame-ancestors 'none'" in headers.get("Content-Security-Policy", "")) == is_page
    assert request(editor_server, "GET", "/js/app.js")[1]["Content-Type"].startswith(
        "text/javascript"
    )
    for route in ("/api.py", "/../api.py", "/js/../../api.py", "/examples/current_roster.csv"):
        assert request(editor_server, "GET", route)[0] == 404


def test_plans_work_over_http(editor_server: EditorServer) -> None:
    status, _, body = request(
        editor_server, "POST", "/api/plan", json.dumps({"config": editor_settings()})
    )
    assert status == 200 and json.loads(body)["filename_prefix"] == "MATH101"


def test_only_real_bugs_print_a_traceback(
    editor_server: EditorServer, capsys: pytest.CaptureFixture[str]
) -> None:
    for error in (BrokenPipeError(), ConnectionResetError(), KeyError("a bug")):
        try:
            raise error
        except Exception:
            editor_server.handle_error(None, ("127.0.0.1", 1))
    shown = capsys.readouterr().err
    assert "KeyError: 'a bug'" in shown and "BrokenPipe" not in shown and "Reset" not in shown


def test_many_requests_at_once_are_all_answered(editor_server: EditorServer) -> None:
    """The page asks for all of its files together, which is more than Python queues by default."""
    assert editor_server.request_queue_size >= 100
    with ThreadPoolExecutor(60) as pool:
        answers = pool.map(lambda _: request(editor_server, "GET", "/js/app.js")[0], range(60))
        assert set(answers) == {200}


@pytest.mark.parametrize(
    ("body", "headers", "status"),
    [
        ("{}", {"Origin": "https://foreign.example"}, 403),
        ("{}", {"Host": "foreign.example"}, 403),
        ("broken", {}, 400),
        ("[]", {}, 400),
        ("", {"Content-Length": "999999999"}, 400),
        ("", {"Content-Length": "invalid"}, 400),
    ],
)
def test_http_invalid_requests_and_foreign_origins_are_rejected(
    editor_server: ThreadingHTTPServer, body: str, headers: dict[str, str], status: int
) -> None:
    result = request(editor_server, "POST", "/api/plan", body, headers)
    assert result[0] == status
    assert "error" in json.loads(result[2])


@pytest.mark.parametrize("no_browser", [False, True])
def test_launcher_and_clean_shutdown(monkeypatch: pytest.MonkeyPatch, no_browser: bool) -> None:
    server = MagicMock()
    server.__enter__.return_value = server
    server.server_port = 8765
    server.serve_forever.side_effect = KeyboardInterrupt
    factory = MagicMock(return_value=server)
    opener = MagicMock()
    monkeypatch.setattr(web_server, "EditorServer", factory)
    monkeypatch.setattr(web_server.webbrowser, "open", opener)
    assert main(["--no-browser"] if no_browser else []) == 0
    factory.assert_called_once_with(("127.0.0.1", 8765), EditorHandler)
    assert opener.call_count == (0 if no_browser else 1)


def test_launcher_port_errors_are_actionable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(["--port", "70000"])
    monkeypatch.setattr(web_server, "EditorServer", MagicMock(side_effect=OSError("in use")))
    with pytest.raises(SystemExit):
        main(["--no-browser"])
    assert "Try another --port" in capsys.readouterr().err
