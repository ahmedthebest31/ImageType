"""The picture itself: wrapping, sizing, backgrounds and the JPEG flatten."""

from __future__ import annotations

from PIL import Image

import main


def a_window():
    return main.ImageTextEditorApp(check_updates=False)


def render(window, **overrides):
    params = dict(
        text="Hello world",
        background_type="solid",
        img_dims=(1200, 675),
        bg_color="black",
        loaded_image=None,
        font_family="Amiri",
        font_style="regular",
        text_color="white",
        fit_to_width=False,
        text_position="center",
        font_size=60,
        for_preview=True,
    )
    params.update(overrides)
    return window.create_image(**params)


def test_a_solid_background_is_the_size_that_was_asked_for(qapp):
    window = a_window()
    image = render(window, text="")
    assert image.size == (1200, 675)
    assert image.getpixel((5, 5)) == (0, 0, 0)
    window.close()


def test_a_transparent_canvas_keeps_its_transparency(qapp):
    window = a_window()
    image = render(window, text="", background_type="transparent")
    assert image.mode == "RGBA"
    assert image.getpixel((5, 5))[3] == 0
    window.close()


def test_a_loaded_photo_is_resized_to_the_canvas(qapp):
    window = a_window()
    photo = Image.new("RGB", (300, 900), (10, 20, 30))
    image = render(window, text="", background_type="existing", loaded_image=photo)
    assert image.size == (1200, 675)
    window.close()


def test_text_is_actually_drawn(qapp):
    window = a_window()
    empty = render(window, text="")
    with_text = render(window, text="HELLO")
    assert empty.tobytes() != with_text.tobytes()
    window.close()


def test_long_text_wraps_instead_of_running_off_the_edge(qapp):
    window = a_window()
    from PIL import ImageDraw, ImageFont

    font = ImageFont.truetype(window.font_paths["regular"], 40)
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    wrapped = window.wrap_text(
        draw,
        "one two three four five six seven eight nine ten eleven twelve",
        font,
        300,
    )
    assert "\n" in wrapped
    for line in wrapped.splitlines():
        assert draw.textlength(line, font=font) <= 300


def test_fit_to_width_keeps_the_text_inside_the_canvas(qapp):
    window = a_window()
    image = render(
        window,
        text="A headline that should fill the width of the picture",
        fit_to_width=True,
        img_dims=(800, 400),
    )
    assert image.size == (800, 400)
    # The top and bottom margins are untouched when the text fits.
    assert image.getpixel((400, 2)) == (0, 0, 0)
    assert image.getpixel((400, 397)) == (0, 0, 0)


def test_a_very_long_word_still_renders(qapp):
    window = a_window()
    image = render(window, text="x" * 500, fit_to_width=True, img_dims=(600, 300))
    assert image.size == (600, 300)


def test_jpeg_flatten_puts_transparency_on_white():
    transparent = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    flat = main.flatten_for_jpeg(transparent)
    assert flat.mode == "RGB"
    assert flat.getpixel((5, 5)) == (255, 255, 255)


def test_jpeg_flatten_keeps_a_solid_picture_as_it_is():
    solid = Image.new("RGB", (10, 10), (12, 34, 56))
    flat = main.flatten_for_jpeg(solid)
    assert flat.getpixel((5, 5)) == (12, 34, 56)


# --- the self test ----------------------------------------------------------

def test_the_self_test_draws_and_saves_both_formats(qapp, capsys):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        assert main.run_self_test(window) == 0
        printed = capsys.readouterr().out
        assert "self-test: png" in printed
        assert "self-test: jpg" in printed
        assert "self-test: ok" in printed
    finally:
        window.close()


def test_the_self_test_fails_when_nothing_is_drawn(qapp, monkeypatch, capsys):
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        monkeypatch.setattr(window, "create_image", lambda **kwargs: None)
        assert main.run_self_test(window) == 1
        assert "self-test: failed" in capsys.readouterr().out
    finally:
        window.close()


def test_fitted_text_never_runs_off_the_picture(qapp):
    """A word that cannot be wrapped used to be sized by height alone."""
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        for dims in ((200, 200), (1080, 1080)):
            image = window.create_image(
                text="ImageType",
                background_type="solid",
                img_dims=dims,
                bg_color="white",
                loaded_image=None,
                font_family="Amiri",
                font_style="bold",
                text_color="black",
                fit_to_width=True,
                text_position="center",
            ).convert("RGB")
            width, height = image.size
            left = [image.getpixel((0, y)) for y in range(0, height, 7)]
            right = [image.getpixel((width - 1, y)) for y in range(0, height, 7)]
            assert set(left) == {(255, 255, 255)}, dims
            assert set(right) == {(255, 255, 255)}, dims
    finally:
        window.close()


def test_the_self_test_leaves_no_render_thread_running(qapp):
    """A thread still running when the process ends takes it down with it."""
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        assert main.run_self_test(window) == 0
    finally:
        window.close()
    assert not window.processing_thread.isRunning()


def test_nothing_the_program_says_can_stop_it(qapp, monkeypatch):
    """A windowed build has no stdout, and a print that raises in a slot stops it.

    That is how --smoke-test came to run for ever on Windows: the print raised
    inside the timer, so the quit after it never ran.
    """
    monkeypatch.setattr("sys.stdout", None)
    main.say("this goes nowhere and must not raise")
    window = main.ImageTextEditorApp(check_updates=False)
    try:
        assert main.run_self_test(window) == 0
    finally:
        window.close()
