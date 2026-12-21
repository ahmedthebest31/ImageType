"""Finding a font file for a family name, and drawing with it."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

import fonts


@pytest.fixture(autouse=True)
def fresh_scan():
    fonts.reset_cache()
    yield
    fonts.reset_cache()


def test_the_system_fonts_are_found():
    faces = fonts.scan(use_cache=False)
    assert faces, "no font files were found on this machine"
    assert all(Path(face.path).is_file() for face in faces)
    assert all(face.family for face in faces)


def test_a_family_name_resolves_to_a_real_file():
    family = fonts.families()[0]
    path = fonts.resolve(family)
    assert path is not None
    assert Path(path).is_file()


def test_a_family_that_is_not_installed_resolves_to_nothing():
    assert fonts.resolve("This Font Does Not Exist", "bold") is None
    assert fonts.resolve("", "regular") is None


def test_a_style_falls_back_within_the_same_family():
    family = fonts.families()[0]
    regular = fonts.resolve(family, "regular")
    assert fonts.resolve(family, "a style nobody has") == regular


def test_the_scan_is_cached_between_calls():
    fonts.scan(use_cache=False)
    first = fonts.scan()
    second = fonts.scan()
    assert first is second


def test_the_cache_file_is_written_and_reused(tmp_path, monkeypatch):
    monkeypatch.setattr(fonts, "cache_path", lambda: tmp_path / "font-index.json")
    fonts.reset_cache()
    first = fonts.scan()
    assert (tmp_path / "font-index.json").is_file()
    fonts.reset_cache()
    again = fonts.scan()
    assert again == first


def _family_that_covers(text):
    """A family, other than Amiri, whose own font file can draw this text.

    The first family in the list is not good enough: it can be a symbol font,
    and then the fallback correctly swaps it for one that has the glyphs and
    the picture comes out the same as Amiri's.
    """
    import glyphs

    for family in fonts.families():
        if family.casefold() == "amiri":
            continue
        path = fonts.resolve(family, "regular")
        if not path or "bold" not in fonts.styles_for(family):
            continue
        if not glyphs.missing_characters(path, text):
            return family
    return None


def test_rendering_uses_the_chosen_font(qapp):
    import main

    window = main.ImageTextEditorApp(check_updates=False)
    family = "DejaVu Sans" if fonts.is_installed("DejaVu Sans") else _family_that_covers("Hello World")
    assert family, "no installed font can draw Latin text in two weights"

    def render(chosen, style="regular"):
        image = window.create_image(
            text="Hello World",
            background_type="solid",
            img_dims=(600, 300),
            bg_color="black",
            loaded_image=None,
            font_family=chosen,
            font_style=style,
            text_color="white",
            fit_to_width=False,
            text_position="center",
            font_size=60,
            for_preview=False,
        )
        return hashlib.sha256(image.tobytes()).hexdigest()

    assert render("Amiri") != render(family)
    assert render(family, "bold") != render(family, "regular")
    window.close()
