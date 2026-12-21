"""The list of sizes the two products offer.

The desktop app and the Android app have to offer the same sizes under the same
names, or a picture made on one does not match the other.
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
# com/ahmedsamy/imagetype/util/EditorModels.kt), the eight it added in 1.3.0.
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


def test_every_android_social_size_is_offered_with_its_pixels():
    offered = {size_id: (width, height) for size_id, _key, width, height in main.IMAGE_SIZES}
    for size_id, pixels in ANDROID_SOCIAL_SIZES.items():
        assert offered.get(size_id) == pixels, size_id


def test_the_three_older_sizes_are_still_offered():
    offered = {size_id: (width, height) for size_id, _key, width, height in main.IMAGE_SIZES}
    assert offered["standard"] == (1200, 675)
    assert offered["square"] == (1080, 1080)
    assert offered["portrait"] == (1080, 1920)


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
