"""Keep finished exams in memory for a short time so the browser can fetch them."""

from __future__ import annotations

import secrets
import time
from threading import Lock
from typing import Any

from ..package import ExamPackage

LIFETIME = 3600
MAX_PACKAGES = 5
CONTENT_TYPES = {
    ".csv": "text/csv; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".pdf": "application/pdf",
    ".zip": "application/zip",
}


def content_type(filename: str) -> str:
    """Named here because mimetypes reads the Windows registry, which can be wrong."""
    return CONTENT_TYPES.get(filename[filename.rfind(".") :], "application/octet-stream")


class DownloadStore:
    """Hold the latest packages, each for one hour, until the server stops."""

    def __init__(self) -> None:
        self.runs: dict[str, tuple[float, ExamPackage]] = {}
        self.lock = Lock()

    def _prune(self) -> None:
        now = time.monotonic()
        self.runs = {key: run for key, run in self.runs.items() if now - run[0] < LIFETIME}
        while len(self.runs) > MAX_PACKAGES:
            del self.runs[next(iter(self.runs))]

    def add(self, exam: ExamPackage) -> dict[str, Any]:
        token = secrets.token_urlsafe(24)
        with self.lock:
            self.runs[token] = (time.monotonic(), exam)
            self._prune()
        return {
            "report": exam.report,
            "files": [
                {"name": name, "url": f"/downloads/{token}/{name}"} for name in sorted(exam.files)
            ],
        }

    def get(self, token: str, filename: str) -> tuple[bytes, str] | None:
        with self.lock:
            self._prune()
            run = self.runs.get(token)
            if run is None or filename not in run[1].files:
                return None
            return run[1].files[filename], content_type(filename)
