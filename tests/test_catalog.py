"""The list of sizes and the palette both products offer.

The desktop app and the Android app have to offer the same sizes under the same
names, and the same colours with the same hex values, or a picture made on one
does not match the other.
"""

from __future__ import annotations

import pytest

import main


@pytest.fixture(autouse=True)
def english():
    """The window is built with translated names, so load the language files."""
    main.CURRENT_LANG = "en"
    main.load_translations()


# Taken from the Android app's ImageDimensions enum (app/src/main/java/
# com/ahmedsamy/imagetype/util/EditorModels.kt).
ANDROID_SIZES = {
    "standard": (1920, 1080),
    "standard_hd": (1280, 720),
    "square": (1080, 1080),
    "portrait": (1080, 1920),
    "four_by_three": (1024, 768),
    "three_by_four": (768, 1024),
    "ultrawide": (2560, 1080),
    "twitter_header": (1500, 500),
    "facebook_post": (1200, 630),
    "facebook_story": (1080, 1920),
    "instagram_post": (1080, 1080),
    "instagram_story": (1080, 1920),
    "youtube_thumbnail": (1280, 720),
    "youtube_shorts": (1080, 1920),
    "x_post": (1600, 900),
    "linkedin_post": (1200, 627),
}

ANDROID_SOCIAL_SIZES = {
    "facebook_post": (1200, 630),
    "facebook_story": (1080, 1920),
    "instagram_post": (1080, 1080),
    "instagram_story": (1080, 1920),
    "youtube_thumbnail": (1280, 720),
    "youtube_shorts": (1080, 1920),
    "x_post": (1600, 900),
    "linkedin_post": (1200, 627),
}

# Taken from the Android app's TextColor enum, hex and all.
ANDROID_COLORS = {
    "white": "#FFFFFF",
    "black": "#000000",
    "red": "#E53935",
    "blue": "#1E88E5",
    "green": "#4CAF50",
    "yellow": "#FFEB3B",
    "orange": "#FB8C00",
    "pink": "#E91E63",
    "purple": "#8E24AA",
    "gray": "#757575",
    "cyan": "#00ACC1",
    "magenta": "#D81B60",
    "lightblue": "#90CAF9",
    "lightgreen": "#A5D6A7",
    "islamicgreen": "#009933",
    "emeraldgreen": "#1B8A5A",
    "royalnavy": "#1A3A6B",
    "deepburgundy": "#7A1F3D",
    "warmgold": "#D4A017",
    "softivory": "#F5F0E1",
    "charcoalslate": "#374151",
    "coral": "#FF6F61",
    "skyblue": "#4FC3F7",
}


def test_every_android_social_size_is_offered_with_its_pixels():
    offered = {size_id: (width, height) for size_id, _key, width, height in main.IMAGE_SIZES}
    for size_id, pixels in ANDROID_SOCIAL_SIZES.items():
        assert offered.get(size_id) == pixels, size_id


def test_the_list_is_exactly_the_android_list():
    offered = {size_id: (width, height) for size_id, _key, width, height in main.IMAGE_SIZES}
    assert offered == ANDROID_SIZES


def test_the_size_combo_lists_every_size_with_a_translated_name(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        combo = window.image_dimensions_combo
        assert combo.count() == len(main.IMAGE_SIZES)
        for index in range(combo.count()):
            name = combo.itemText(index)
            assert name and not name.startswith("image_dimensions_"), name
            assert "(" in name and "x" in name, name
    finally:
        window.close()


def test_the_palette_matches_the_android_app():
    assert main.COLORS == ANDROID_COLORS


def test_both_colour_combos_offer_the_whole_palette(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        for combo in (window.text_color_combo, window.background_color_combo):
            assert combo.count() == len(ANDROID_COLORS)
            stored = {combo.itemData(index) for index in range(combo.count())}
            assert stored == set(ANDROID_COLORS)
            for index in range(combo.count()):
                assert not combo.itemText(index).startswith("color_"), combo.itemText(index)
    finally:
        window.close()


def test_a_colour_name_is_drawn_as_the_android_hex_value(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        image = window.create_image(
            text="",
            background_type="solid",
            img_dims=(40, 40),
            bg_color="coral",
            loaded_image=None,
            font_family="Amiri",
            font_style="regular",
            text_color="white",
            fit_to_width=False,
            text_position="center",
            for_preview=True,
        )
        assert image.getpixel((0, 0)) == (0xFF, 0x6F, 0x61)
    finally:
        window.close()


def test_the_light_colours_are_the_ones_that_need_a_dark_outline():
    assert main.is_light_color("softivory")
    assert main.is_light_color("skyblue")
    assert not main.is_light_color("royalnavy")
    assert not main.is_light_color("black")


def test_an_unknown_colour_is_handed_to_pillow_unchanged():
    # A template written by an older build stores "lightblue", not a hex value.
    assert main.color_value("lightblue") == "#90CAF9"
    assert main.color_value("#123456") == "#123456"
