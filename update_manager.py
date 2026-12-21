"""Check for, fetch and verify a new version, then hand it to Windows to install.

The update information comes from GitHub, so this module treats it as untrusted
input: the manifest must have the right shape, the version must really be newer,
the download link must be https on a GitHub release host, the file must look like
a Windows installer, and its SHA-256 must match the checksum published with the
same release before anything is run.

The limit of that, stated plainly: version.json and the checksum file are
published from the same repository. This protects against a corrupted or
hijacked download, not against the repository itself being taken over.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

import requests
from PySide6.QtCore import QCoreApplication, QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressDialog,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

GITHUB_VERSION_URL = "https://raw.githubusercontent.com/ahmedthebest31/ImageType/main/version.json"
RELEASE_PAGE_URL = "https://github.com/ahmedthebest31/ImageType/releases/latest"

# Only these hosts may serve an update. GitHub's release assets redirect to its
# object storage, so those hosts are allowed for the redirect and no other.
ALLOWED_DOWNLOAD_HOSTS = frozenset(
    {
        "github.com",
        "www.github.com",
        "objects.githubusercontent.com",
        "github-releases.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)
CHECKSUMS_FILENAME = "checksums-windows.txt"
MAX_DOWNLOAD_BYTES = 300 * 1024 * 1024
USER_AGENT = "imagetype-updater"
VERSION_PATTERN = re.compile(r"^\d+(\.\d+)*$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
PE_MAGIC = b"MZ"


class UpdateError(Exception):
    """A refusal or a failure with a message the window can show."""

    def __init__(self, key: str, **params: Any) -> None:
        super().__init__(key)
        self.key = key
        self.params = params


@dataclass(frozen=True)
class Release:
    """A published version that is safe to offer."""

    version: str
    url: str
    whats_new: str


def version_tuple(text: str) -> tuple[int, ...]:
    parts = [int(part) for part in str(text).strip().split(".") if part.isdigit()]
    return tuple(parts) or (0,)


def compare_versions(v1: str, v2: str) -> int:
    """Compare dotted version strings numerically. Returns 1, -1, or 0."""
    p1 = list(version_tuple(v1))
    p2 = list(version_tuple(v2))
    length = max(len(p1), len(p2))
    p1.extend([0] * (length - len(p1)))
    p2.extend([0] * (length - len(p2)))
    if p1 > p2:
        return 1
    if p1 < p2:
        return -1
    return 0


def is_allowed_download_url(url: str) -> tuple[bool, str]:
    """Only https on a GitHub release host may be downloaded from."""
    if not url or not isinstance(url, str):
        return False, "empty"
    parts = urlsplit(url.strip())
    if parts.scheme != "https":
        return False, "not https"
    host = (parts.hostname or "").lower()
    if host not in ALLOWED_DOWNLOAD_HOSTS:
        return False, f"host {host or 'unknown'} is not GitHub"
    return True, ""


def checksums_url_for(download_url: str) -> str:
    """The checksum file sits next to the installer in the same release."""
    base, _, _ = download_url.rstrip("/").rpartition("/")
    return f"{base}/{CHECKSUMS_FILENAME}"


def parse_checksums(text: str) -> dict[str, str]:
    """Read a sha256sum-style file into {file name: hash}."""
    found: dict[str, str] = {}
    for line in str(text).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line)
        if not match:
            continue
        digest, name = match.group(1).lower(), match.group(2).strip()
        found[Path(name).name] = digest
    return found


def parse_release(payload: Any, current_version: str, language: str = "en") -> Release:
    """Validate the manifest and return the release, or raise UpdateError."""
    if not isinstance(payload, dict):
        raise UpdateError("msg_update_manifest_invalid")
    version = payload.get("version")
    url = payload.get("direct_download_url")
    whats_new = payload.get("whats_new", "")
    if not isinstance(version, str) or not VERSION_PATTERN.match(version.strip()):
        raise UpdateError("msg_update_manifest_invalid")
    if not isinstance(url, str) or not url.strip():
        raise UpdateError("msg_update_manifest_invalid")
    if not isinstance(whats_new, (str, dict)):
        raise UpdateError("msg_update_manifest_invalid")
    version = version.strip()
    if compare_versions(version, current_version) <= 0:
        # Older and equal are both refused: an update never moves backwards.
        raise UpdateError(
            "msg_update_not_newer", version=version, current=current_version
        )
    allowed, reason = is_allowed_download_url(url)
    if not allowed:
        raise UpdateError("msg_update_bad_host", reason=reason, url=url)
    if isinstance(whats_new, dict):
        chosen = whats_new.get(language) or whats_new.get("en")
        if chosen is None and whats_new:
            chosen = next(iter(whats_new.values()))
        whats_new = str(chosen or "")
    return Release(version=version, url=url.strip(), whats_new=str(whats_new))


def looks_like_installer(path: Path) -> tuple[bool, str]:
    """Cheap sanity checks before a file is allowed to run."""
    try:
        size = path.stat().st_size
    except OSError:
        return False, "missing"
    if size <= 0:
        return False, "empty"
    if path.suffix.lower() not in {".exe", ".msi"}:
        return False, "wrong extension"
    try:
        with open(path, "rb") as handle:
            head = handle.read(2)
    except OSError:
        return False, "unreadable"
    if head != PE_MAGIC:
        return False, "not a Windows program"
    return True, ""


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 256), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_checksum(
    path: Path, checksums: dict[str, str], filename: str | None = None
) -> str:
    """Compare the file with the published checksum, or raise UpdateError."""
    if not checksums:
        raise UpdateError("msg_update_checksum_missing")
    name = Path(filename or path.name).name
    expected = checksums.get(name)
    if not expected:
        raise UpdateError("msg_update_checksum_missing", file=name)
    actual = sha256_of(path)
    if actual != expected:
        raise UpdateError("msg_update_checksum_mismatch", file=name)
    return actual


class Updater:
    """The network side, with no Qt in it, so it can be tested with fakes."""

    def __init__(
        self,
        manifest_url: str = GITHUB_VERSION_URL,
        session: Any | None = None,
        timeout: tuple[float, float] = (10, 30),
        max_bytes: int = MAX_DOWNLOAD_BYTES,
    ) -> None:
        self.manifest_url = manifest_url
        self.session = session or requests.Session()
        self.timeout = timeout
        self.max_bytes = max_bytes

    # -- manifest -----------------------------------------------------------
    def fetch_manifest(self) -> dict:
        try:
            response = self.session.get(
                self.manifest_url,
                timeout=self.timeout,
                headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"},
            )
            response.raise_for_status()
            return json.loads(response.content.decode("utf-8", "replace"))
        except UpdateError:
            raise
        except requests.exceptions.Timeout as error:
            raise UpdateError("msg_update_timeout", detail=str(error)) from error
        except requests.exceptions.RequestException as error:
            raise UpdateError("msg_update_network", detail=str(error)) from error
        except (ValueError, UnicodeDecodeError) as error:
            raise UpdateError("msg_update_manifest_invalid") from error

    def check(self, current_version: str, language: str = "en") -> Release | None:
        """Return the release to offer, or None when there is nothing newer."""
        payload = self.fetch_manifest()
        try:
            return parse_release(payload, current_version, language)
        except UpdateError as error:
            if error.key == "msg_update_not_newer":
                return None
            raise

    # -- download -----------------------------------------------------------
    def _open_stream(self, url: str):
        allowed, reason = is_allowed_download_url(url)
        if not allowed:
            raise UpdateError("msg_update_bad_host", reason=reason, url=url)
        try:
            response = self.session.get(
                url,
                stream=True,
                timeout=self.timeout,
                headers={"User-Agent": USER_AGENT},
                allow_redirects=True,
            )
            response.raise_for_status()
        except requests.exceptions.Timeout as error:
            raise UpdateError("msg_update_timeout", detail=str(error)) from error
        except requests.exceptions.RequestException as error:
            raise UpdateError("msg_update_network", detail=str(error)) from error
        # Every hop, including the redirect to object storage, must stay on GitHub.
        for hop in list(getattr(response, "history", []) or []) + [response]:
            final_url = getattr(hop, "url", "") or ""
            allowed, reason = is_allowed_download_url(final_url)
            if not allowed:
                response.close()
                raise UpdateError("msg_update_bad_host", reason=reason, url=final_url)
        declared = int(response.headers.get("content-length", 0) or 0)
        if declared > self.max_bytes:
            response.close()
            raise UpdateError("msg_update_too_large")
        return response, declared

    def fetch_text(self, url: str, not_found_key: str = "msg_update_network") -> str:
        try:
            response, _ = self._open_stream(url)
        except UpdateError as error:
            if error.key == "msg_update_network" and "404" in str(error.params.get("detail", "")):
                raise UpdateError(not_found_key) from error
            raise
        try:
            chunks = []
            size = 0
            for chunk in response.iter_content(chunk_size=8192):
                if not chunk:
                    continue
                size += len(chunk)
                if size > 1024 * 1024:
                    raise UpdateError("msg_update_checksum_missing")
                chunks.append(chunk)
            return b"".join(chunks).decode("utf-8", "replace")
        except requests.exceptions.RequestException as error:
            raise UpdateError("msg_update_network", detail=str(error)) from error
        finally:
            response.close()

    def download(
        self,
        release: Release,
        dest_dir: Path | None = None,
        progress: Callable[[int], None] | None = None,
    ) -> Path:
        """Download, sanity check and checksum the installer. Nothing runs here."""
        dest_dir = Path(dest_dir or tempfile.gettempdir())
        dest_dir.mkdir(parents=True, exist_ok=True)
        filename = Path(release.url.split("?")[0]).name or "ImageType_Setup.exe"
        target = dest_dir / filename
        partial = target.with_suffix(target.suffix + ".part")

        response, declared = self._open_stream(release.url)
        downloaded = 0
        try:
            with open(partial, "wb") as handle:
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    downloaded += len(chunk)
                    if downloaded > self.max_bytes:
                        raise UpdateError("msg_update_too_large")
                    handle.write(chunk)
                    if progress and declared > 0:
                        progress(min(100, int(downloaded * 100 / declared)))
        except requests.exceptions.RequestException as error:
            partial.unlink(missing_ok=True)
            raise UpdateError("msg_update_network", detail=str(error)) from error
        except UpdateError:
            partial.unlink(missing_ok=True)
            raise
        finally:
            response.close()

        if declared and downloaded < declared:
            partial.unlink(missing_ok=True)
            raise UpdateError("msg_update_truncated", got=downloaded, expected=declared)

        partial.replace(target)
        plausible, reason = looks_like_installer(target)
        if not plausible:
            target.unlink(missing_ok=True)
            raise UpdateError("msg_update_not_installer", reason=reason)

        try:
            checksums_text = self.fetch_text(
                checksums_url_for(release.url), not_found_key="msg_update_checksum_missing"
            )
            verify_checksum(target, parse_checksums(checksums_text), filename)
        except UpdateError:
            # A file that could not be checked is not left where it could be run.
            target.unlink(missing_ok=True)
            raise
        if progress:
            progress(100)
        return target


# --- Qt layer --------------------------------------------------------------

ERROR_FALLBACKS = {
    "msg_update_manifest_invalid": (
        "The update information published on GitHub could not be read, so nothing was changed."
    ),
    "msg_update_bad_host": (
        "The update link does not point at a GitHub release, so it was not used."
    ),
    "msg_update_checksum_missing": (
        "The release publishes no checksum for this file, so the download was not run."
    ),
    "msg_update_checksum_mismatch": (
        "The downloaded file does not match the checksum published with the release, so it "
        "was not run. Download it yourself from the release page if you trust it."
    ),
    "msg_update_not_installer": (
        "The downloaded file is not a Windows installer, so it was not run."
    ),
    "msg_update_truncated": (
        "The download stopped before it finished, so it was thrown away. Try again."
    ),
    "msg_update_too_large": "The download is larger than this program will accept.",
    "msg_update_timeout": "GitHub did not answer in time.",
    "msg_update_network": "Could not reach GitHub.",
    "msg_update_not_newer": "The published version is not newer than the one you have.",
}


def describe_error(tr_func: Callable, error: UpdateError) -> str:
    """Turn an UpdateError into a sentence in the user's language.

    A translation is used when the language file has one; the English text is
    the fallback, and the technical detail stays in it so a bug report can
    carry it.
    """
    fallback = ERROR_FALLBACKS.get(error.key, "The update could not be completed.")
    detail = str(error.params.get("detail", "") or "").strip()
    if detail and error.key in ("msg_update_timeout", "msg_update_network"):
        fallback = f"{fallback} {detail}"
    try:
        text = tr_func(error.key)
    except Exception:
        return fallback
    if not text or text == error.key:
        return fallback
    return text


class VersionChecker(QThread):
    update_available = Signal(object)
    no_update = Signal()
    failed = Signal(str)

    def __init__(
        self,
        current_version: str,
        updater: Updater | None = None,
        language: str = "en",
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.current_version = current_version
        self.updater = updater or Updater()
        self.language = language
        self.error_detail: Optional[UpdateError] = None

    def run(self) -> None:
        try:
            release = self.updater.check(self.current_version, self.language)
        except UpdateError as error:
            self.error_detail = error
            self.failed.emit(error.key)
            return
        except Exception as error:  # never let a traceback reach the window
            self.error_detail = UpdateError("msg_update_network", detail=str(error))
            self.failed.emit(self.error_detail.key)
            return
        if release is None:
            self.no_update.emit()
        else:
            self.update_available.emit(release)


class Downloader(QThread):
    progress = Signal(int)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(
        self, release: Release, updater: Updater | None = None, parent: Optional[QObject] = None
    ) -> None:
        super().__init__(parent)
        self.release = release
        self.updater = updater or Updater()
        self.error_detail: Optional[UpdateError] = None

    def run(self) -> None:
        try:
            path = self.updater.download(self.release, progress=self.progress.emit)
        except UpdateError as error:
            self.error_detail = error
            self.failed.emit(error.key)
            return
        except Exception as error:  # never let a traceback reach the window
            self.error_detail = UpdateError("msg_update_network", detail=str(error))
            self.failed.emit(self.error_detail.key)
            return
        self.finished.emit(str(path))


class UpdateDialog(QDialog):
    def __init__(
        self, new_version: str, whats_new: str, tr: Callable, parent: Optional[QWidget] = None
    ) -> None:
        super().__init__(parent)
        self.tr_func = tr
        self.setWindowTitle(tr("dialog_title_update_available"))
        self.setMinimumSize(450, 350)
        self.setAccessibleName(tr("dialog_title_update_available") + " Dialog")

        layout = QVBoxLayout(self)

        title_label = QLabel(f"<b>{tr('dialog_title_update_available')} - v{new_version}</b>")
        title_label.setAccessibleName(f"New version {new_version} available")
        layout.addWidget(title_label)

        whats_new_label = QLabel(f"<b>{tr('whats_new_title')}:</b>")
        layout.addWidget(whats_new_label)

        self.text_area = QPlainTextEdit()
        self.text_area.setReadOnly(True)
        self.text_area.setPlainText(whats_new)
        self.text_area.setAccessibleName(tr("whats_new_title"))
        layout.addWidget(self.text_area)

        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        self.btn_skip = QPushButton("Skip This Version")
        self.btn_skip.setText(tr("button_skip_version") if tr("button_skip_version") != "button_skip_version" else "Skip This Version")
        self.btn_skip.setAccessibleName("Skip this version")

        self.btn_remind = QPushButton("Remind Me Later")
        self.btn_remind.setText(tr("button_remind_later") if tr("button_remind_later") != "button_remind_later" else "Remind Me Later")
        self.btn_remind.setAccessibleName("Remind me later")

        self.btn_update = QPushButton("Update Now")
        self.btn_update.setText(tr("button_update_now") if tr("button_update_now") != "button_update_now" else "Update Now")
        self.btn_update.setAccessibleName("Update now")
        self.btn_update.setStyleSheet("font-weight: bold;")

        btn_layout.addWidget(self.btn_skip)
        btn_layout.addWidget(self.btn_remind)
        btn_layout.addWidget(self.btn_update)
        layout.addLayout(btn_layout)

        self.btn_skip.clicked.connect(self.reject_skip)
        self.btn_remind.clicked.connect(self.reject_remind)
        self.btn_update.clicked.connect(self.accept_update)

        self.action: str = "remind"

    def reject_skip(self) -> None:
        self.action = "skip"
        self.reject()

    def reject_remind(self) -> None:
        self.action = "remind"
        self.reject()

    def accept_update(self) -> None:
        self.action = "update"
        self.accept()


class UpdateManager(QObject):
    def __init__(
        self,
        parent_widget: QWidget,
        tr_func: Callable,
        load_config: Callable,
        save_config: Callable,
        current_version: str,
        updater: Updater | None = None,
    ) -> None:
        super().__init__(parent_widget)
        self.parent_widget = parent_widget
        self.tr = tr_func
        self.load_config = load_config
        self.save_config = save_config
        self.current_version = current_version
        self.updater = updater or Updater()
        self.silent: bool = False
        self.progress_dialog: Optional[QProgressDialog] = None
        self.checker_thread: Optional[VersionChecker] = None
        self.downloader_thread: Optional[Downloader] = None
        self.last_release: Optional[Release] = None

    # -- checking -----------------------------------------------------------
    def check_for_updates(self, silent: bool = True) -> None:
        self.silent = silent

        if sys.platform != "win32":
            # The installer this offers is a Windows program, so offering it
            # anywhere else would download a file the user cannot run.
            if not silent:
                self._open_release_page(
                    "Automatic updates are available on Windows only. "
                    "The release page has the download for this system."
                )
            return

        if not silent:
            self.progress_dialog = QProgressDialog(
                self._text("checking_updates", "Checking for updates..."),
                "",
                0,
                0,
                self.parent_widget,
            )
            self.progress_dialog.setWindowTitle(self.tr("dialog_title_about"))
            self.progress_dialog.setCancelButton(None)
            self.progress_dialog.setModal(True)
            self.progress_dialog.show()

        language = getattr(self.load_config(), "language", "en")
        self.checker_thread = VersionChecker(
            self.current_version, self.updater, language, self
        )
        self.checker_thread.update_available.connect(self._on_update_available)
        self.checker_thread.no_update.connect(self._on_no_update)
        self.checker_thread.failed.connect(self._on_check_failed)
        self.checker_thread.finished.connect(self._cleanup_progress)
        self.checker_thread.start()

    def _text(self, key: str, fallback: str) -> str:
        try:
            text = self.tr(key)
        except Exception:
            return fallback
        return fallback if not text or text == key else text

    def _cleanup_progress(self) -> None:
        if self.progress_dialog:
            self.progress_dialog.close()
            self.progress_dialog = None

    def _on_update_available(self, release: Release) -> None:
        self.last_release = release
        config = self.load_config()
        if self.silent and config.get("skipped_version") == release.version:
            return

        whats_new = release.whats_new or self._text(
            "msg_no_new_features", "No new features listed."
        )
        dialog = UpdateDialog(release.version, whats_new, self.tr, self.parent_widget)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.action == "update":
            self._start_download(release)
        elif dialog.action == "skip":
            config["skipped_version"] = release.version
            self.save_config(config)

    def _on_no_update(self) -> None:
        if not self.silent:
            QMessageBox.information(
                self.parent_widget,
                self._text("dialog_title_no_update", "No Update"),
                self._text("msg_no_update", "You are using the latest version."),
            )

    def _on_check_failed(self, _key: str) -> None:
        error = getattr(self.checker_thread, "error_detail", None) or UpdateError(_key)
        if not self.silent:
            self._report_error(describe_error(self.tr, error))

    # -- downloading --------------------------------------------------------
    def _start_download(self, release: Release) -> None:
        self.progress_dialog = QProgressDialog(
            self._text("downloading_update_label", "Downloading update..."),
            self._text("button_cancel", "Cancel"),
            0,
            100,
            self.parent_widget,
        )
        self.progress_dialog.setWindowTitle(
            self._text("downloading_update_title", "Downloading Update")
        )
        self.progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self.progress_dialog.setAutoClose(True)
        self.progress_dialog.setAutoReset(True)

        self.downloader_thread = Downloader(release, self.updater, self)
        self.progress_dialog.canceled.connect(self.downloader_thread.terminate)
        self.downloader_thread.progress.connect(self.progress_dialog.setValue)
        self.downloader_thread.finished.connect(self._on_download_finished)
        self.downloader_thread.failed.connect(self._on_download_failed)
        self.downloader_thread.start()
        self.progress_dialog.show()

    def _on_download_finished(self, file_path: str) -> None:
        if self.progress_dialog:
            self.progress_dialog.close()
            self.progress_dialog = None
        plausible, reason = looks_like_installer(Path(file_path))
        if not plausible:
            self._report_error(
                describe_error(self.tr, UpdateError("msg_update_not_installer", reason=reason))
            )
            return
        try:
            subprocess.Popen([file_path, "/VERYSILENT", "/SUPPRESSMSGBOXES"])
        except OSError as error:
            self._report_error(
                f"{self._text('msg_update_launch_failed', 'Could not start the installer')}: {error}"
            )
            return
        QCoreApplication.quit()

    def _on_download_failed(self, key: str) -> None:
        if self.progress_dialog:
            self.progress_dialog.close()
            self.progress_dialog = None
        error = getattr(self.downloader_thread, "error_detail", None) or UpdateError(key)
        self._report_error(describe_error(self.tr, error))

    def _open_release_page(self, message: str) -> None:
        box = QMessageBox(self.parent_widget)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(self._text("dialog_title_no_update", "No Update"))
        box.setText(message)
        page_button = box.addButton(
            self._text("button_open_release_page", "Open the release page"),
            QMessageBox.ButtonRole.ActionRole,
        )
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is page_button:
            QDesktopServices.openUrl(QUrl(RELEASE_PAGE_URL))

    def _report_error(self, message: str) -> None:
        """One place for a failure: the reason and a way to the release page."""
        box = QMessageBox(self.parent_widget)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(self._text("dialog_title_error", "Error"))
        box.setText(message)
        page_button = box.addButton(
            self._text("button_open_release_page", "Open the release page"),
            QMessageBox.ButtonRole.ActionRole,
        )
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is page_button:
            QDesktopServices.openUrl(QUrl(RELEASE_PAGE_URL))
