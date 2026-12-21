"""Templates: what is saved, what is restored, and old files still loading."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import main

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


# --- migration --------------------------------------------------------------

def test_a_template_from_the_old_editor_is_translated():
    legacy = {
        "name": "قديم",
        "background_type": "لون ثابت",
        "background_color": "أزرق فاتح",
        "text_color": "أبيض",
        "image_dimensions": "أبعاد قياسية (1200x675)",
        "text_position": "أعلى المنتصف",
        "bold": True,
        "italic": False,
        "quran": False,
    }
    migrated = main.migrate_template(legacy)
    assert migrated["background_type"] == "solid"
    assert migrated["background_color"] == "lightblue"
    assert migrated["text_color"] == "white"
    assert migrated["image_dimensions"] == (1200, 675)  # the file's own value
    assert migrated["text_position"] == "top_center"
    assert migrated["font_style"] == "bold"
    assert "bold" not in migrated and "quran" not in migrated


def test_the_quran_style_survives_migration():
    migrated = main.migrate_template({"quran": True, "bold": False, "italic": False})
    assert migrated["font_style"] == "quran"


def test_a_new_style_template_is_left_alone():
    template = {"font_style": "italic", "image_dimensions": [1080, 1920]}
    migrated = main.migrate_template(template)
    assert migrated["font_style"] == "italic"
    assert migrated["image_dimensions"] == (1080, 1920)


def test_a_broken_template_does_not_raise():
    assert main.migrate_template(None) == {}
    assert main.migrate_template("nonsense") == {}
    assert "image_dimensions" not in main.migrate_template({"image_dimensions": "not a size"})


# --- file names -------------------------------------------------------------

@pytest.mark.parametrize(
    "name,expected",
    [
        ("my template", "my template"),
        ("../outside", "_outside"),
        ("a/b\\c", "a_b_c"),
        ("  spaced  ", "spaced"),
        ("", ""),
        ("   ", ""),
    ],
)
def test_a_template_name_cannot_leave_the_folder(name, expected):
    assert main.sanitize_template_name(name) == expected


def test_a_long_name_is_cut():
    assert len(main.sanitize_template_name("x" * 500)) <= 80


# --- shipped templates ------------------------------------------------------

def test_every_shipped_template_is_readable():
    files = sorted(TEMPLATES.glob("*.json"))
    assert files, "the templates folder is empty"
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        migrated = main.migrate_template(data)
        assert migrated.get("name"), path.name
        assert migrated.get("background_type") in {"solid", "transparent", "existing"}, path.name
        assert isinstance(migrated.get("image_dimensions"), tuple), path.name
        assert migrated.get("font_style") in {
            "regular",
            "bold",
            "italic",
            "bold_italic",
            "quran",
        }, path.name


# --- the window -------------------------------------------------------------

def test_saving_and_applying_a_template_keeps_the_text_and_the_size(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    window.text_input.setPlainText("KEEP ME")
    window.font_size_spinbox.setValue(38)
    window._set_combo_by_data(window.image_quality_combo, 60)
    window._set_combo_by_data(window.image_dimensions_combo, (1080, 1080))
    window._set_combo_by_data(window.text_position_combo, "bottom_left")

    saved = window.current_template_data("round trip")

    other = main.ImageTextEditorApp(check_updates=False)
    other.text_input.setPlainText("")
    other.apply_template(saved)

    assert other.text_input.toPlainText() == "KEEP ME"
    assert other.font_size_spinbox.value() == 38
    assert other.image_quality_combo.currentData() == 60
    assert other.image_dimensions_combo.currentData() == (1080, 1080)
    assert other.text_position_combo.currentData() == "bottom_left"
    window.close()
    other.close()


def test_every_shipped_template_can_be_applied(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    for path in sorted(TEMPLATES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        window.apply_template(data)
        assert window.text_input.toPlainText(), path.name
        expected = main.size_dimensions(data.get("image_dimension", "")) or tuple(
            data.get("image_dimensions", (1920, 1080))
        )
        assert window.image_dimensions_combo.currentData() == expected, path.name
    window.close()


def test_a_size_is_restored_by_name_when_another_size_has_the_same_pixels(qapp):
    """Three sizes are 1080x1920; the template has to bring back the right name."""
    main.CURRENT_LANG = "en"
    main.load_translations()
    window = main.ImageTextEditorApp(check_updates=False)
    window._set_combo_by_id(window.image_dimensions_combo, "instagram_story")
    assert window.image_dimensions_combo.currentData() == (1080, 1920)
    saved = window.current_template_data("story")

    other = main.ImageTextEditorApp(check_updates=False)
    other.apply_template(saved)

    assert other.current_size_id() == "instagram_story"
    # The name shown is the one in the language the window is running in.
    expected = main.TRANSLATIONS[main.CURRENT_LANG]["image_dimensions_instagram_story"]
    assert other.image_dimensions_combo.currentText() == expected
    window.close()
    other.close()


def test_a_template_that_only_stored_pixels_still_applies(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    window.apply_template({"name": "old", "text": "x", "image_dimensions": [1600, 900]})
    assert window.image_dimensions_combo.currentData() == (1600, 900)
    window.close()
