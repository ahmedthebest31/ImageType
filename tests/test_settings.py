"""Defaults, the system theme and language, and what a size number means."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import main


@pytest.fixture(autouse=True)
def english():
    main.CURRENT_LANG = "en"
    main.load_translations()


def test_a_fresh_install_starts_dark_and_in_english(monkeypatch, tmp_path):
    """A system that is set up badly must not hand the user a broken look."""
    monkeypatch.setattr(main, "CONFIG_FILE", str(tmp_path / "config.json"))
    config = main.load_config()
    assert config["theme"] == "dark_theme.qss"
    assert config["language"] == "en"


def test_the_system_theme_draws_with_no_stylesheet(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        window.change_theme("dark_theme.qss")
        assert qapp.styleSheet()
        window.change_theme("system")
        assert qapp.styleSheet() == ""
    finally:
        window.change_theme("dark_theme.qss")
        window.close()


def test_the_theme_menu_offers_the_system_and_the_files(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        names = [action.text() for action in window.themes_menu.actions()]
        assert main.TRANSLATIONS["en"]["theme_system"] in names
        assert len(names) >= 3
    finally:
        window.close()


def test_the_language_menu_offers_the_system_first(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        actions = window.language_menu.actions()
        assert actions[0].text() == main.TRANSLATIONS["en"]["language_system"]
    finally:
        window.close()


def test_system_language_falls_back_to_english_when_it_is_not_shipped(monkeypatch):
    monkeypatch.setattr(main, "system_language", lambda: "en")
    assert main.resolve_language("system") == "en"


def test_an_unknown_language_falls_back_to_english():
    assert main.resolve_language("klingon") == "en"
    assert main.resolve_language("ar") == "ar"


def test_choosing_the_system_language_remembers_the_choice(monkeypatch, tmp_path, qapp):
    monkeypatch.setattr(main, "CONFIG_FILE", str(tmp_path / "config.json"))
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        window.change_language("system")
        saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
        assert saved["language"] == "system"
        assert main.CURRENT_LANG in main.available_languages()
    finally:
        window.change_language("en")
        window.close()


# --- the shadow ------------------------------------------------------------

def test_the_shadow_starts_on_like_the_phone(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        assert window.enable_shadow_checkbox.isChecked()
        assert window.get_current_params()["enable_shadow"] is True
    finally:
        window.close()


def test_a_new_template_keeps_the_shadow_on(qapp, monkeypatch):
    window = main.ImageTextEditorApp(check_updates=False)
    monkeypatch.setattr(main.QMessageBox, "information", lambda *a, **k: None)
    try:
        window.enable_shadow_checkbox.setChecked(False)
        window.new_template()
        assert window.enable_shadow_checkbox.isChecked()
    finally:
        window.close()


# --- the font size ---------------------------------------------------------

def test_the_size_box_is_the_size_that_is_drawn(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        assert window.font_size_spinbox.minimum() == 10
        assert window.font_size_spinbox.maximum() == 200
        assert window.font_size_spinbox.value() == 60
        window.font_size_spinbox.setValue(96)
        assert window.get_current_params()["font_size"] == 96
    finally:
        window.close()


def test_an_old_template_keeps_the_size_it_used_to_draw(qapp):
    """24 in the old box meant 120 drawn, and the phone's number means drawn."""
    migrated = main.migrate_template({"name": "old", "font_size": 24})
    assert migrated["font_size"] == 120
    assert migrated["font_size_unit"] == "px"


def test_an_old_template_size_is_clamped_to_the_new_range():
    assert main.migrate_template({"font_size": 100})["font_size"] == 200
    assert main.migrate_template({"font_size": 1})["font_size"] == 10


def test_a_new_template_keeps_its_number(qapp, tmp_path):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        window.font_size_spinbox.setValue(96)
        saved = window.current_template_data("new")
        assert saved["font_size"] == 96
        assert saved["font_size_unit"] == "px"
        other = main.ImageTextEditorApp(check_updates=False)
        other.apply_template(saved)
        assert other.font_size_spinbox.value() == 96
        other.close()
    finally:
        window.close()


def test_every_shipped_template_keeps_the_size_it_draws():
    folder = Path(main.TEMPLATES_DIR)
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        migrated = main.migrate_template(data)
        assert migrated["font_size_unit"] == "px", path.name
        assert 10 <= migrated["font_size"] <= 200, path.name


# --- the phone's starting point -------------------------------------------

def test_a_new_window_starts_where_the_phone_starts(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        assert window.current_size_id() == "square"
        assert window.image_dimensions_combo.currentData() == (1080, 1080)
        assert window.font_family_combo.currentText() == "Cairo"
        assert window.fit_to_width_checkbox.isChecked()
        assert window.enable_outline_checkbox.isChecked()
        assert window.enable_shadow_checkbox.isChecked()
        assert window.image_quality_combo.currentData() == 100
        assert window.text_color_combo.currentData() == "white"
        assert window.background_color_combo.currentData() == "black"
    finally:
        window.close()


def test_the_quality_names_show_the_percentage_like_the_phone(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        texts = [
            window.image_quality_combo.itemText(index)
            for index in range(window.image_quality_combo.count())
        ]
        assert texts == ["100% (High)", "80% (Medium)", "60% (Low)"]
    finally:
        window.close()


def test_the_outline_is_as_thick_as_the_phone_draws_it():
    """8% of the text size, so it scales with the text instead of being fixed."""
    assert main.outline_width_for(20) == 2
    assert main.outline_width_for(60) == 5
    assert main.outline_width_for(200) == 16
    assert main.outline_width_for(200, enabled=False) == 0
    assert main.outline_width_for(4) == 1
