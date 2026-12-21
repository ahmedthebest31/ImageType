"""Where the program's files are, and where the user's files go."""

from __future__ import annotations

import sys
from pathlib import Path

import main


def test_the_resources_come_from_the_folder_the_program_runs_from():
    """Not from Documents, not from beside the executable: from inside itself."""
    resources = main.PathProvider.resources_dir()
    assert resources.is_absolute()
    assert (resources / "languages" / "en.json").is_file()
    assert (resources / "themes").is_dir()
    assert (resources / "templates").is_dir()


def test_a_frozen_copy_reads_its_resources_from_the_bundle(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert main.PathProvider.resources_dir() == tmp_path


def test_the_user_folder_is_one_place_per_user(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "linux")
    assert main.PathProvider.user_dir() == tmp_path / "imagetype"
    assert main.PathProvider.get_config_path() == tmp_path / "imagetype" / "config.json"
    assert main.PathProvider.get_user_templates_dir() == tmp_path / "imagetype" / "templates"


def test_the_user_folder_on_windows_is_appdata(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")
    assert main.PathProvider.user_dir() == tmp_path / "ImageType"


def test_the_user_folder_on_macos_is_application_support(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert main.PathProvider.user_dir() == (
        tmp_path / "Library" / "Application Support" / "ImageType"
    )


def test_the_user_folders_are_created_and_are_not_the_resources():
    main.PathProvider.setup_user_dirs()
    assert main.PathProvider.get_user_templates_dir().is_dir()
    assert main.PathProvider.get_user_templates_dir() != Path(main.TEMPLATES_DIR)
    # Nothing is copied into them: the shipped templates stay where they ship.
    assert not (main.PathProvider.get_user_templates_dir() / "آية_قرآنية.json").exists()


def test_the_program_never_writes_beside_itself():
    """The failure he has seen in other programs: the exe cannot find its files.

    Everything the program reads is inside the bundle, and everything it writes
    is in the user folder, so a copied folder, a shortcut and a different drive
    all work the same.
    """
    resources = main.PathProvider.resources_dir()
    user = main.PathProvider.user_dir()
    assert not str(main.CONFIG_FILE).startswith(str(resources))
    assert Path(main.CONFIG_FILE).parent == user
    assert Path(main.LANGUAGES_DIR).parent == resources
    assert Path(main.THEMES_DIR).parent == resources
    assert Path(main.FONTS_DIR).parent == resources
    assert Path(main.TEMPLATES_DIR).parent == resources
    assert Path(main.USER_TEMPLATES_DIR).parent == user
