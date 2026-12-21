"""Where the program keeps its files, and where it looks for them."""

from __future__ import annotations

from pathlib import Path

import main


def test_documents_dir_is_absolute():
    path = main.PathProvider.documents_dir()
    assert path.is_absolute()


def test_documents_dir_falls_back_to_the_home_folder(monkeypatch):
    class NoDocuments:
        @staticmethod
        def writableLocation(_location):
            return ""

    import PySide6.QtCore as qtcore

    monkeypatch.setattr(qtcore, "QStandardPaths", NoDocuments)
    assert main.PathProvider.documents_dir() == Path.home() / "Documents"


def test_an_installed_copy_reads_its_assets_from_documents(monkeypatch, tmp_path):
    monkeypatch.setattr(main.PathProvider, "documents_dir", classmethod(lambda cls: tmp_path))
    monkeypatch.setattr(main.PathProvider, "_is_frozen", staticmethod(lambda: True))
    monkeypatch.setattr(
        main.PathProvider, "_get_app_dir", classmethod(lambda cls: tmp_path / "app")
    )
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "installed.tag").write_text("", encoding="utf-8")

    base = main.PathProvider._get_base_dir()
    assert base == tmp_path / "Ahmed Samy" / "ImageType"


def test_a_portable_copy_reads_its_assets_next_to_the_program(monkeypatch, tmp_path):
    monkeypatch.setattr(main.PathProvider, "_is_frozen", staticmethod(lambda: True))
    monkeypatch.setattr(
        main.PathProvider, "_get_app_dir", classmethod(lambda cls: tmp_path / "app")
    )
    (tmp_path / "app").mkdir()
    assert main.PathProvider._get_base_dir() == tmp_path / "app" / "data"
