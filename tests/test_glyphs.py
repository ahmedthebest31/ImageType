"""Fonts: which characters they have, and which file gets used to draw."""

from __future__ import annotations

from pathlib import Path

import pytest

import fonts
import glyphs
import main

AMIRI = Path(main.FONTS_DIR) / "Amiri" / "Amiri-Regular.ttf"
CAIRO = Path(main.FONTS_DIR) / "cairo" / "Cairo-Regular.ttf"

ARABIC = "بسم الله"
# Amiri is an Arabic font with Latin in it, and no Chinese: a character it
# certainly does not have, on any machine.
CHINESE = "\u4e2d\u6587"


@pytest.fixture(autouse=True)
def english():
    main.CURRENT_LANG = "en"
    main.load_translations()


def test_the_bundled_fonts_are_readable():
    assert AMIRI.is_file()
    assert CAIRO.is_file()


def test_the_character_map_finds_arabic_in_amiri():
    assert glyphs.covers(str(AMIRI), "ب")
    assert glyphs.covers(str(AMIRI), "A")
    assert glyphs.missing_characters(str(AMIRI), ARABIC) == []


def test_a_character_the_font_does_not_have_is_reported():
    assert not glyphs.covers(str(AMIRI), "\u4e2d")
    assert glyphs.missing_characters(str(AMIRI), "abc" + CHINESE) == list(CHINESE)


def test_whitespace_is_never_reported_as_missing():
    assert glyphs.missing_characters(str(AMIRI), "a b\tc\n") == []


def test_the_reader_handles_a_font_that_is_not_there():
    assert glyphs.missing_characters("/nowhere/missing.ttf", "abc") == ["a", "b", "c"]


def test_the_bundled_fonts_are_offered_in_the_picker(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        families = {
            window.font_family_combo.itemText(index)
            for index in range(window.font_family_combo.count())
        }
        assert "Amiri" in families
        assert "Cairo" in families, "the bundled Cairo font could not be picked"
    finally:
        window.close()


def test_amiri_offers_the_styles_it_has_and_the_quran_style(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        window.font_family_combo.setCurrentText("Amiri")
        styles = [
            window.font_style_combo.itemData(index)
            for index in range(window.font_style_combo.count())
        ]
        assert styles == ["regular", "bold", "italic", "bold_italic", "quran"]
    finally:
        window.close()


def test_a_family_without_italic_does_not_offer_it(qapp):
    """Cairo ships in weights only; offering Italic there did nothing at all."""
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        window.font_family_combo.setCurrentText("Cairo")
        styles = [
            window.font_style_combo.itemData(index)
            for index in range(window.font_style_combo.count())
        ]
        assert "italic" not in styles
        assert "bold" in styles
        assert "quran" not in styles
    finally:
        window.close()


def test_a_font_that_covers_the_text_is_kept(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        assert window._font_that_covers(str(AMIRI), ARABIC) == str(AMIRI)
        assert window._font_that_covers(str(CAIRO), ARABIC) == str(CAIRO)
    finally:
        window.close()


def test_a_font_without_the_glyphs_is_swapped_for_one_that_has_them(qapp, monkeypatch):
    """The order is the bundled Amiri, the bundled Cairo, then anything installed."""
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        monkeypatch.setattr(glyphs, "missing_characters", lambda path, text: [] if path == str(CAIRO) else ["中"])
        monkeypatch.setattr(fonts, "find_covering", lambda text, limit=250: None)
        assert window._font_that_covers("/some/latin-only.otf", CHINESE) == str(CAIRO)
    finally:
        window.close()


def test_the_best_available_font_is_used_when_none_has_everything(qapp, monkeypatch):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        def missing(path, text):
            return {
                "/some/latin-only.otf": ["中", "文"],
                str(AMIRI): ["中"],
                str(CAIRO): ["中", "文"],
            }[path]

        monkeypatch.setattr(glyphs, "missing_characters", missing)
        monkeypatch.setattr(fonts, "find_covering", lambda text, limit=250: None)
        assert window._font_that_covers("/some/latin-only.otf", CHINESE) == str(AMIRI)
    finally:
        window.close()


def test_arabic_text_with_a_latin_font_still_draws(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        image = window.create_image(
            text=ARABIC,
            background_type="solid",
            img_dims=(400, 200),
            bg_color="white",
            loaded_image=None,
            font_family="Cairo",
            font_style="bold",
            text_color="black",
            fit_to_width=False,
            text_position="center",
            font_size=60,
        )
        # Something was drawn: the picture is not the plain background.
        assert image.convert("L").getextrema() != (255, 255)
    finally:
        window.close()
