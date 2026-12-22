"""The package metadata and the run-from-this-folder scripts stay in step."""

import subprocess
import sys
from pathlib import Path

import pytest

import exam_seating_generator

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def test_versions_match() -> None:
    assert exam_seating_generator.__version__ == PROJECT["version"]


def test_requirements_file_lists_the_same_versions_as_the_package() -> None:
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert requirements == PROJECT["dependencies"]


@pytest.mark.parametrize(
    "command",
    [
        [str(ROOT / "generate.py")],
        [str(ROOT / "configure.py")],
        ["-m", "exam_seating_generator"],
    ],
)
def test_commands_start_from_other_folders(tmp_path: Path, command: list[str]) -> None:
    result = subprocess.run(
        [sys.executable, *command, "--help"],
        cwd=ROOT if command[0] == "-m" else tmp_path,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert "usage:" in result.stdout
