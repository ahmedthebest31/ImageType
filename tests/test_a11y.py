"""What a screen reader is told, and the layout the language asks for."""

from __future__ import annotations

import main


def test_an_announcement_is_sent_to_the_accessibility_layer(qapp, monkeypatch):
    from PySide6.QtGui import QAccessible

    sent = []
    monkeypatch.setattr(QAccessible, "updateAccessibility", lambda event: sent.append(event))

    window = main.ImageTextEditorApp(check_updates=False)
    window.announce("Copied to the clipboard.")

    assert window.status_label.text() == "Copied to the clipboard."
    assert sent, "no accessibility event was sent"
    assert sent[-1].message() == "Copied to the clipboard."
    window.close()


def test_the_status_line_is_announced_but_not_in_the_tab_order(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    assert window.status_label.accessibleName()
    assert window.status_label.focusPolicy() == window.status_label.focusPolicy().NoFocus
    window.close()


def test_the_preview_says_it_is_ready_once_the_edits_stop(qapp):
    import time

    window = main.ImageTextEditorApp(check_updates=False)
    window.text_input.setPlainText("announce me")
    window.update_preview_live()
    deadline = time.time() + 5
    while time.time() < deadline and "ready" not in window.status_label.text().lower():
        qapp.processEvents()
        time.sleep(0.01)
    assert "ready" in window.status_label.text().lower()
    window.close()


def test_arabic_mirrors_the_window(qapp):
    from PySide6.QtCore import Qt

    main.apply_layout_direction(qapp, "ar")
    assert qapp.layoutDirection() == Qt.LayoutDirection.RightToLeft
    main.apply_layout_direction(qapp, "en")
    assert qapp.layoutDirection() == Qt.LayoutDirection.LeftToRight


def test_the_about_dialog_can_grow(qapp):
    window = main.ImageTextEditorApp(check_updates=False)
    dialog = main.AboutDialog(window)
    assert dialog.minimumWidth() >= 400
    assert dialog.minimumSize() != dialog.maximumSize()
    window.close()
