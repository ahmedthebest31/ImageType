"""The preview thread: never blocks the window, always finishes, closes cleanly."""

from __future__ import annotations

import time

import main


def pump(app, seconds: float, until=None):
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        if until is not None and until():
            return True
        time.sleep(0.01)
    return until() if until is not None else True


def test_typing_does_not_wait_for_a_render(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    window.text_input.setPlainText("start")
    pump(qapp, 0.3)

    started = time.time()
    for character in "abcdefghijklmnopqrst":
        window.text_input.insertPlainText(character)
        qapp.processEvents()
    elapsed = time.time() - started

    # Rendering a 1200x675 canvas takes a few hundred milliseconds; typing a
    # line of text must not.
    assert elapsed < 1.0, f"typing took {elapsed:.2f}s"
    window.close()


def test_a_preview_still_arrives(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    window.generated_image = None
    window.text_input.setPlainText("preview me")
    window.update_preview_live()
    assert pump(qapp, 5, lambda: window.generated_image is not None)
    window.close()


def test_only_the_last_of_a_burst_is_drawn(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    seen = []
    window.processing_thread.finished_image.connect(
        lambda image, qimage, action: seen.append(action)
    )
    for text in ("one", "two", "three"):
        window.text_input.setPlainText(text)
        window.update_preview_live()
        qapp.processEvents()
    pump(qapp, 5, lambda: bool(seen))
    # The burst is coalesced, so far fewer renders than edits come back.
    assert len(seen) < 3
    window.close()


def test_closing_during_a_render_is_safe(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    window.text_input.setPlainText("a long line of text " * 40)
    window.update_preview_live()
    qapp.processEvents()
    window.close()
    qapp.processEvents()
    assert not window.processing_thread.isRunning()


def test_a_render_that_raises_is_reported_not_swallowed(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    reported = []
    window.render_failed.connect(reported.append)

    def explode(**_kwargs):
        raise ValueError("bad geometry")

    window.create_image = explode
    window.text_input.setPlainText("boom")
    window.update_preview_live()
    pump(qapp, 5, lambda: bool(reported))
    assert reported and "bad geometry" in reported[0]
    window.close()
