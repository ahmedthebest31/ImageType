"""Find the font file behind a family name and a style.

Pillow draws text from a font file, not from a family name: asking it for
"Segoe UI" raises, because it only searches a few directories for a file name.
Qt knows the families that are installed but cannot hand back the file they
live in. This module closes that gap: it reads the font files the system has,
notes the family and style each one carries, and answers with a path.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

FONT_SUFFIXES = frozenset({".ttf", ".otf", ".ttc", ".ttf-collection"})
CACHE_VERSION = 1

# Style names as the fonts themselves spell them, mapped to the four the editor
# offers. Anything unknown is kept under its own name and only used as a last
# resort for its family.
STYLE_ALIASES = {
    "regular": "regular",
    "book": "regular",
    "roman": "regular",
    "normal": "regular",
    "": "regular",
    "bold": "bold",
    "semibold": "bold",
    "semi bold": "bold",
    "demibold": "bold",
    "italic": "italic",
    "oblique": "italic",
    "bold italic": "bold_italic",
    "bolditalic": "bold_italic",
    "bold oblique": "bold_italic",
}


@dataclass(frozen=True)
class FontFace:
    family: str
    style: str
    path: str


_EXTRA_DIRECTORIES: list[Path] = []


def add_directory(path: Path) -> None:
    """Also look for fonts in this folder, before the platform's own.

    The program ships Amiri and Cairo beside itself, and a bundled font is as
    usable as an installed one, so it belongs in the same list.
    """
    directory = Path(path)
    if directory not in _EXTRA_DIRECTORIES:
        _EXTRA_DIRECTORIES.append(directory)
        reset_cache()


def font_directories() -> list[Path]:
    """The folders the platform keeps fonts in."""
    directories: list[Path] = list(_EXTRA_DIRECTORIES)
    if sys.platform.startswith("win"):
        windows = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
        directories.append(Path(windows) / "Fonts")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            directories.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    elif sys.platform == "darwin":
        directories += [
            Path("/System/Library/Fonts"),
            Path("/System/Library/Fonts/Supplemental"),
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        ]
    else:
        directories += [
            Path.home() / ".local" / "share" / "fonts",
            Path.home() / ".fonts",
            Path("/usr/local/share/fonts"),
            Path("/usr/share/fonts"),
        ]
        for extra in (os.environ.get("XDG_DATA_HOME"), os.environ.get("XDG_DATA_DIRS")):
            for entry in (extra or "").split(os.pathsep):
                if entry:
                    directories.append(Path(entry) / "fonts")
    return directories


def cache_path() -> Path:
    """Where the scan is remembered between runs."""
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / "ImageType" / "font-index.json"
    return Path.home() / ".cache" / "imagetype" / "font-index.json"


def _read_face(path: Path) -> FontFace | None:
    """The family and style a font file carries, or None if it cannot be read."""
    try:
        from PIL import ImageFont

        font = ImageFont.truetype(str(path), 12)
        family, style = font.getname()
    except Exception:
        return None
    if not family:
        return None
    return FontFace(family=str(family), style=str(style or ""), path=str(path))


def _files(directories, max_depth: int = 4) -> list[Path]:
    """Every font file under these folders, without walking forever."""
    found: list[Path] = []
    seen: set[Path] = set()
    for directory in directories:
        if not directory.is_dir():
            continue
        root_depth = len(directory.parts)
        for folder, subfolders, names in os.walk(directory, onerror=lambda _error: None):
            current = Path(folder)
            if len(current.parts) - root_depth >= max_depth:
                subfolders[:] = []
            for name in sorted(names):
                if Path(name).suffix.lower() not in FONT_SUFFIXES:
                    continue
                path = current / name
                if path in seen:
                    continue
                seen.add(path)
                found.append(path)
    return found


def _stamp(paths: list[Path]) -> str:
    parts = []
    for path in paths:
        try:
            stats = path.stat()
        except OSError:
            continue
        parts.append(f"{path}|{stats.st_size}|{int(stats.st_mtime)}")
    return "\n".join(parts)


def _load_cache(stamp: str) -> list[FontFace] | None:
    try:
        payload = json.loads(cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if payload.get("version") != CACHE_VERSION or payload.get("stamp") != stamp:
        return None
    try:
        return [FontFace(**item) for item in payload["faces"]]
    except (KeyError, TypeError):
        return None


def _save_cache(stamp: str, faces: list[FontFace]) -> None:
    target = cache_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": CACHE_VERSION,
            "stamp": stamp,
            "faces": [face.__dict__ for face in faces],
        }
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(temp, target)
    except OSError:
        return


_CACHE: list[FontFace] | None = None
_CACHE_LOCK = threading.Lock()


def scan(use_cache: bool = True) -> list[FontFace]:
    """Every font face on this machine, read once per run."""
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    with _CACHE_LOCK:
        if _CACHE is not None:
            return _CACHE
        paths = _files(font_directories())
        stamp = _stamp(paths)
        if use_cache:
            cached = _load_cache(stamp)
            if cached is not None:
                _CACHE = cached
                return _CACHE
        faces = []
        for path in paths:
            face = _read_face(path)
            if face is not None:
                faces.append(face)
        _CACHE = faces
        if use_cache:
            _save_cache(stamp, faces)
        return _CACHE


def reset_cache() -> None:
    global _CACHE
    _CACHE = None


def families() -> list[str]:
    """Every family name, alphabetically, without duplicates."""
    seen = {}
    for face in scan():
        seen.setdefault(face.family.casefold(), face.family)
    return sorted(seen.values(), key=str.casefold)


def _style_key(style: str) -> str:
    return STYLE_ALIASES.get(" ".join(style.split()).casefold(), style.casefold())


def resolve(family: str, style: str = "regular") -> str | None:
    """The file to draw with, or None when this family is not installed."""
    wanted_family = (family or "").strip().casefold()
    if not wanted_family:
        return None
    matches = [face for face in scan() if face.family.casefold() == wanted_family]
    if not matches:
        return None
    wanted_style = _style_key(style or "regular")
    by_style: dict[str, FontFace] = {}
    for face in matches:
        by_style.setdefault(_style_key(face.style), face)
    for candidate in (wanted_style, "regular", "bold", "italic", "bold_italic"):
        if candidate in by_style:
            return by_style[candidate].path
    return matches[0].path


def styles_for(family: str) -> set[str]:
    """The styles this family really has a file for.

    Cairo ships in six weights and no italic, so asking it for italic would
    otherwise draw the regular file and say nothing.
    """
    wanted = (family or "").strip().casefold()
    if not wanted:
        return set()
    return {
        _style_key(face.style)
        for face in scan()
        if face.family.casefold() == wanted
    }


def is_installed(family: str) -> bool:
    return resolve(family) is not None


def find_covering(text: str, limit: int = 250) -> str | None:
    """A font file that can draw every character of the text, if one is there.

    The scan stops after a bounded number of faces so a render is never held up
    by a machine with thousands of fonts.
    """
    import glyphs

    if not text:
        return None
    for face in scan():
        if limit <= 0:
            return None
        limit -= 1
        try:
            if not glyphs.missing_characters(face.path, text):
                return face.path
        except Exception:
            continue
    return None
