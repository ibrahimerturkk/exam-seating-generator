"""Generate real packages over HTTP, import room libraries, and detect list.csv."""

import io
import json
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest
from pypdf import PdfReader

from exam_seating_generator.cli import main
from exam_seating_generator.package import ExamPackage
from exam_seating_generator.web import api, downloads, library
from exam_seating_generator.web.api import (
    api_request,
    find_nearby_roster,
    generate_exam,
)
from exam_seating_generator.web.downloads import DownloadStore
from exam_seating_generator.web.library import room_library, starter_library
from exam_seating_generator.web.server import EditorServer
from tests.test_editor import counted, editor_settings, request, roster, upload

ROOT = Path(__file__).resolve().parents[1]


def ready_config() -> dict[str, Any]:
    return counted(1, 2, section_policy="keep_together")


def test_libraries_import_templates_and_full_configs_without_exam_data() -> None:
    starter = starter_library()
    assert [r["name"] for r in starter["rooms"]] == ["EE03", "EE04", "EE05"]
    assert all("student_count" not in r and "section" not in r for r in starter["rooms"])
    assert starter["rooms"][0]["aisles_after"] == [2, 4]
    saved = upload(json.dumps(starter).encode(), "room_library.json")
    assert api_request("/api/library/import", saved) == starter
    exam = (ROOT / "examples/current_exam.toml").read_bytes()
    assert api_request("/api/library/import", upload(exam, "current_exam.toml")) == starter
    assert api_request("/api/library/save", {"rooms": starter["rooms"]}) == starter
    raw = editor_settings()
    raw["rooms"][0]["blocked_seats"] = ["1A"]
    raw["rooms"][0]["section"] = "1"
    raw["section_policy"] = "separate_rooms"
    assert room_library(raw)["rooms"][0]["blocked_seats"] == ["1A"]


@pytest.mark.parametrize(
    "raw",
    [
        None,
        [],
        {},
        {"version": 2, "rooms": []},
        {"version": True, "rooms": []},
        {"unexpected": 1, "rooms": []},
        {"rooms": [1]},
        {"rooms": [{"name": "A", "rows": 1, "columns": 2, "typo": 1}]},
        {"rooms": [{"name": "A", "rows": 0, "columns": 2}]},
        {"room_defaults": [], "rooms": [{}]},
    ],
)
def test_invalid_room_libraries_are_rejected(raw: Any) -> None:
    with pytest.raises(ValueError):
        room_library(raw)


def test_nearby_roster_detects_exact_legacy_format_without_exposing_it_on_get(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "list.csv"
    monkeypatch.chdir(tmp_path)
    assert path in api.nearby_paths() and {p.name for p in api.nearby_paths()} == {"list.csv"}
    monkeypatch.setattr(api, "nearby_paths", lambda: [path])
    assert find_nearby_roster() == {"found": False, "filename": "list.csv"}
    with pytest.raises(ValueError, match="No list.csv"):
        api_request("/api/nearby-roster", {})
    content = "\ufeff\r\nSection: 1\r\n1\tÖztürk\tÇağrı İhsan\t00000001\r\n2\tÖrnekbaş    Can Deniz\t00000002\r\n\r\nSection: 2\r\n1\tGüz\tİpek Tuna\t00000003 \t\r\n"
    path.write_bytes(content.encode("utf-8"))
    assert "content" not in find_nearby_roster()
    result = api_request("/api/nearby-roster", {"path": "/unrelated/private/file"})
    assert result["students"] == 3
    assert result["sections"] == {"1": 2, "2": 1}
    assert result["names"] == ["Öztürk, Çağrı İhsan", "Örnekbaş, Can Deniz", "Güz, İpek Tuna"]
    assert "Çağrı İhsan" in result["content"]
    path.write_bytes(b"x" * (api.MAX_UPLOAD + 1))
    with pytest.raises(ValueError, match="smaller than 1 MB"):
        api_request("/api/nearby-roster", {})


def test_roster_summary_shows_names_to_confirm_and_rejects_duplicates() -> None:
    result = api_request("/api/roster", upload(roster()))
    assert result["filename"] == "roster.csv" and result["students"] == 3
    assert result["sections"] == {"1": 1, "2": 2} and result["notes"] == []
    assert result["names"][0] == "Öztürk, Çağrı"
    with pytest.raises(ValueError, match="roster.csv lists student ID 001 more than once"):
        api_request("/api/roster", upload(roster() + "001,Other,Person,1\n"))


def test_turkish_excel_roster_keeps_its_letters_from_upload_to_pdf() -> None:
    windows = roster().replace(",", ";").replace("Çağrı", "İpek Ağça").encode("cp1254")
    summary = api_request("/api/roster", upload(windows))
    assert "Windows-1254" in summary["notes"][0] and "İpek Ağça" in summary["notes"][0]
    exam = generate_exam({"config": ready_config(), "roster": summary["content"]})
    pages = PdfReader(io.BytesIO(exam.files["MATH101_Door_Lists.pdf"])).pages
    assert "Öztürk İpek Ağça 001" in " ".join(" ".join(p.extract_text().split()) for p in pages)


@pytest.mark.parametrize(
    ("route", "body"),
    [
        ("/api/roster", {}),
        ("/api/roster", {"data": 1, "filename": "a.csv"}),
        ("/api/roster", {"data": "YQ==", "filename": 1}),
        ("/api/roster", {"data": "not base64", "filename": "a.csv"}),
        ("/api/roster", upload(b"x" * (api.MAX_UPLOAD + 1))),
        ("/api/roster", upload(b"PK\x03\x04workbook", "students.xlsx")),
        ("/api/roster", upload(b"PK\x03\x04archive", "MATH101_Exam_Package.zip")),
        ("/api/library/import", {}),
        ("/api/library/import", upload("{", "library.json")),
        ("/api/library/save", {}),
        ("/unknown", {}),
    ],
)
def test_bad_workflow_requests_are_actionable(route: str, body: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        api_request(route, body)


def test_web_generation_produces_real_verified_files_and_preserves_saved_seats() -> None:
    raw = ready_config()
    exam = generate_exam({"config": raw, "roster": roster()})
    assert exam.report["result"] == "PASS"
    assert exam.report["assigned_students"] == 3
    assert "output" not in exam.report
    assert len(PdfReader(io.BytesIO(exam.files["MATH101_Door_Lists.pdf"])).pages) == 2
    with ZipFile(io.BytesIO(exam.files["MATH101_Exam_Package.zip"])) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist()) == set(exam.files) - {"MATH101_Exam_Package.zip"}
    manifest = json.loads(exam.files["manifest.json"])
    assert manifest["reused_assignments"] is False
    assert "reuse_assignments_file" not in manifest["config"]

    saved = exam.files["MATH101_Assignments.csv"].decode("utf-8-sig")
    raw["seed"] = "another seed"
    replay = generate_exam({"config": raw, "roster": roster(), "published": saved})
    assert replay.files["MATH101_Assignments.csv"] == exam.files["MATH101_Assignments.csv"]
    assert replay.report["published_seats"]["kept"] == 3
    assert replay.report["published_seats"]["rooms_to_reprint"] == []
    manifest = json.loads(replay.files["manifest.json"])
    assert manifest["reused_assignments"] is True
    assert manifest["config"]["reuse_assignments_file"] == "MATH101_Assignments.csv"


def test_setups_saved_in_the_editor_reprint_the_same_seats_from_the_command_line(
    tmp_path: Path,
) -> None:
    first = generate_exam({"config": ready_config(), "roster": roster()})
    late = roster() + "004,Late,Arrival,1\n"
    body = {
        "config": {**ready_config(), "seed": "changed later"},
        "roster": late,
        "published": first.files["MATH101_Assignments.csv"].decode("utf-8-sig"),
    }
    setup, exam = api_request("/api/plan", body), generate_exam(body)
    (tmp_path / "exam.toml").write_text(setup["toml"], encoding="utf-8")
    (tmp_path / "students.csv").write_text(late, encoding="utf-8")
    newest = exam.files["MATH101_Assignments.csv"]
    (tmp_path / "MATH101_Assignments.csv").write_bytes(newest)
    main(["--config", str(tmp_path / "exam.toml"), "--output", str(tmp_path / "again")])
    assert (tmp_path / "again/MATH101_Assignments.csv").read_bytes() == newest


@pytest.mark.parametrize(
    "case",
    ["missing-roster", "bad-roster", "missing-saved", "bad-types", "bad-saved", "bad-counts"],
)
def test_generation_refuses_incomplete_or_invalid_inputs(case: str) -> None:
    raw = ready_config()
    body: dict[str, Any] = {"config": raw, "roster": roster()}
    if case == "missing-roster":
        body.pop("roster")
    elif case == "bad-roster":
        body["roster"] = "bad"
    elif case == "missing-saved":
        raw["reuse_assignments_file"] = "/any/path.csv"
    elif case == "bad-types":
        body["published"] = ["student_id,room,seat"]
    elif case == "bad-counts":
        raw["rooms"][0]["student_count"] = 2
    else:
        body["published"] = "student_id,room,seat\nunknown,A,1A\n"
    with pytest.raises(ValueError):
        generate_exam(body)


def test_downloads_expire_are_bounded_and_do_not_allow_arbitrary_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [1.0]
    monkeypatch.setattr(downloads.time, "monotonic", lambda: now[0])
    store = DownloadStore()
    exam = ExamPackage({"result": "PASS"}, {"exam.pdf": b"%PDF-test"})
    first = store.add(exam)["files"][0]["url"].split("/")[2]
    assert store.get(first, "exam.pdf") == (b"%PDF-test", "application/pdf")
    assert store.get(first, "../secret") is None
    assert store.get("unknown", "exam.pdf") is None
    for _ in range(5):
        store.add(exam)
    assert len(store.runs) == 5 and store.get(first, "exam.pdf") is None
    last = next(iter(store.runs))
    now[0] += 3600
    assert store.get(last, "exam.pdf") is None and not store.runs


def test_generation_downloads_and_workflow_routes_over_http(
    editor_server: EditorServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "list.csv"
    path.write_text(roster())
    monkeypatch.setattr(api, "nearby_paths", lambda: [path])
    assert request(editor_server, "GET", "/api/library")[0] == 200
    assert "content" not in json.loads(request(editor_server, "GET", "/api/nearby-roster")[2])
    status, _, payload = request(editor_server, "POST", "/api/nearby-roster", "{}")
    assert status == 200 and json.loads(payload)["students"] == 3
    assert request(editor_server, "GET", "/api/missing")[0] == 404
    assert (
        request(editor_server, "GET", "/api/library", headers={"Host": "foreign.example"})[0] == 403
    )
    status, _, payload = request(
        editor_server,
        "POST",
        "/api/generate",
        json.dumps({"config": ready_config(), "roster": roster()}),
    )
    assert status == 200
    generated = json.loads(payload)
    assert generated["report"]["result"] == "PASS"
    for file in generated["files"]:
        status, headers, content = request(editor_server, "GET", file["url"])
        assert status == 200 and content
        assert headers["Content-Disposition"] == f'attachment; filename="{file["name"]}"'
        # A PDF opens in a tab, where the browser can print it.
        headers = request(editor_server, "GET", f"{file['url']}?view")[1]
        assert headers["Content-Disposition"] == f'inline; filename="{file["name"]}"'
    assert request(editor_server, "GET", "/downloads/unknown/file.pdf")[0] == 404
    assert request(editor_server, "GET", "/downloads/invalid")[0] == 404
    before = len(editor_server.downloads.runs)
    assert (
        request(editor_server, "POST", "/api/generate", json.dumps({"config": ready_config()}))[0]
        == 400
    )
    assert len(editor_server.downloads.runs) == before


def test_library_load_error_is_an_api_error(
    editor_server: EditorServer, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(library, "STARTER_ROOMS", tmp_path / "missing.toml")
    status, _, body = request(editor_server, "GET", "/api/library")
    assert status == 400 and "error" in json.loads(body)
