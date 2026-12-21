"""Check that every place the version appears agrees.

The version is written once, in version.py. The Windows resource file is
generated from it, the installer takes it on the command line, and the update
manifest is written by the release workflow. This script is what the release
workflow runs before building anything, and what the test suite runs on every
push, so the four numbers cannot drift apart again.

Exit status is 1 when anything disagrees, and the message names the file.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_version_module(root: Path = ROOT) -> str:
    text = (root / "version.py").read_text(encoding="utf-8")
    match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.M)
    if not match:
        raise SystemExit("version.py does not define APP_VERSION")
    return match.group(1)


def read_pyproject_version(root: Path = ROOT) -> str | None:
    """The static version, if pyproject still pins one. It must not."""
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
    return match.group(1) if match else None


def read_resource_version(root: Path = ROOT) -> str | None:
    text = (root / "file_version_info.txt").read_text(encoding="utf-8")
    match = re.search(r"filevers=\((\d+),\s*(\d+),\s*(\d+)", text)
    if not match:
        return None
    return ".".join(match.groups())


def read_installer_version(root: Path = ROOT) -> str | None:
    text = (root / "imagetype_build.iss").read_text(encoding="utf-8")
    match = re.search(r'#define MyAppVersion\s+"([^"]+)"', text)
    return match.group(1) if match else None


def read_manifest_version(root: Path = ROOT) -> str | None:
    try:
        return json.loads((root / "version.json").read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        return None


def collect(root: Path = ROOT) -> dict[str, str | None]:
    return {
        "version.py": read_version_module(root),
        "pyproject.toml": read_pyproject_version(root),
        "file_version_info.txt": read_resource_version(root),
        "imagetype_build.iss": read_installer_version(root),
        "version.json": read_manifest_version(root),
    }


def problems(tag: str | None = None, root: Path = ROOT) -> list[str]:
    found = collect(root)
    expected = found["version.py"]
    messages = []
    if found["pyproject.toml"] is not None:
        messages.append(
            f"pyproject.toml pins version {found['pyproject.toml']}; "
            "it must read it from version.py instead"
        )
    for name, value in found.items():
        if name in ("version.py", "pyproject.toml"):
            continue
        if value != expected:
            messages.append(f"{name} says {value!r}, version.py says {expected!r}")
    if tag is not None:
        wanted = tag[1:] if tag[:1] in ("v", "V") else tag
        if wanted != expected:
            messages.append(f"the tag is {tag!r}, version.py says {expected!r}")
    return messages


def main(argv: list[str]) -> int:
    tag = argv[1] if len(argv) > 1 else None
    found = collect()
    for name, value in found.items():
        print(f"{name}: {value}")
    messages = problems(tag)
    for message in messages:
        print(f"::error::{message}")
    return 1 if messages else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
