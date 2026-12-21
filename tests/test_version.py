"""The version appears in five places, and they must all say the same thing."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from version import APP_VERSION

ROOT = Path(__file__).resolve().parent.parent


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_version = load_script("check_version")
write_version_info = load_script("write_version_info")


def test_version_looks_like_a_version():
    parts = APP_VERSION.split(".")
    assert parts and all(part.isdigit() for part in parts)


def test_every_file_agrees_with_version_py():
    assert check_version.problems() == []


def test_the_release_tag_must_match():
    assert check_version.problems(f"v{APP_VERSION}") == []
    assert check_version.problems(APP_VERSION) == []
    assert check_version.problems("v9.9.9") != []


def test_pyproject_does_not_pin_a_second_version():
    assert check_version.read_pyproject_version() is None


def test_the_windows_resource_file_is_generated_not_edited():
    committed = (ROOT / "file_version_info.txt").read_text(encoding="utf-8")
    assert committed == write_version_info.render(APP_VERSION)


def test_the_manifest_points_at_the_published_release():
    import json

    manifest = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
    assert manifest["version"] == APP_VERSION
    assert f"/download/v{APP_VERSION}/" in manifest["direct_download_url"]
    assert manifest["direct_download_url"].endswith(".exe")
    assert isinstance(manifest["whats_new"], dict)
    assert manifest["whats_new"].get("en")


@pytest.mark.parametrize("name", ["imagetype_build.iss", "version.json", "version.py"])
def test_files_that_carry_the_version_exist(name):
    assert (ROOT / name).is_file()
