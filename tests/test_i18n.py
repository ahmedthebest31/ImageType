"""Every string the program asks for exists, in every language, with the same
number of placeholders."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LANGUAGES = ROOT / "languages"
SOURCES = ["main.py", "update_manager.py"]


def language_files() -> dict[str, dict[str, str]]:
    files = {}
    for path in sorted(LANGUAGES.glob("*.json")):
        files[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return files


def used_keys() -> set[str]:
    keys: set[str] = set()
    for name in SOURCES:
        text = (ROOT / name).read_text(encoding="utf-8")
        keys |= set(re.findall(r'tr\(\s*["\']([a-zA-Z0-9_]+)["\']', text))
        keys |= set(re.findall(r'_text\(\s*["\']([a-zA-Z0-9_]+)["\']', text))
    return keys


def placeholders(value: str) -> int:
    return len(re.findall(r"\{\}", value))


def test_every_language_file_loads():
    files = language_files()
    assert files, "no language files"
    assert "en" in files


@pytest.mark.parametrize("lang", sorted(language_files()))
def test_every_string_the_code_asks_for_is_translated(lang):
    files = language_files()
    missing = sorted(used_keys() - set(files[lang]))
    assert missing == [], f"{lang}.json is missing {missing}"


def test_all_languages_have_the_same_keys():
    files = language_files()
    reference = set(files["en"])
    for lang, data in files.items():
        assert set(data) == reference, f"{lang}.json differs from en.json"


@pytest.mark.parametrize("lang", sorted(language_files()))
def test_no_translation_is_empty(lang):
    files = language_files()
    empty = sorted(key for key, value in files[lang].items() if not str(value).strip())
    assert empty == [], f"{lang}.json has empty values: {empty}"


@pytest.mark.parametrize("lang", sorted(language_files()))
def test_placeholders_match_the_english_text(lang):
    files = language_files()
    reference = files["en"]
    problems = []
    for key, value in files[lang].items():
        if key not in reference:
            continue
        if placeholders(value) != placeholders(reference[key]):
            problems.append(key)
    assert problems == [], f"{lang}.json has a different number of placeholders in {problems}"
