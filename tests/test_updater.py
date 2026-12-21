"""The updater is fed fake responses, so nothing here touches the network."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

import update_manager as um


class FakeResponse:
    def __init__(self, body: bytes = b"", status: int = 200, headers=None, url: str = "", history=None):
        self.body = body
        self.status_code = status
        self.headers = headers or {}
        self.url = url
        self.history = history or []
        self.closed = False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise um.requests.exceptions.HTTPError(f"{self.status_code} Client Error")

    def iter_content(self, chunk_size=8192):
        for start in range(0, len(self.body), chunk_size):
            yield self.body[start:start + chunk_size]

    @property
    def content(self):
        return self.body

    def json(self):
        import json

        return json.loads(self.body.decode("utf-8"))

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, responses):
        self.responses = responses
        self.requested = []

    def get(self, url, **kwargs):
        self.requested.append(url)
        response = self.responses.get(url)
        if response is None:
            raise um.requests.exceptions.ConnectionError("no route")
        if isinstance(response, Exception):
            raise response
        return response


def pe_payload(size: int = 4096) -> bytes:
    return b"MZ" + b"\x00" * (size - 2)


def release(url: str = "https://github.com/o/r/releases/download/v3.1.0/ImageType_Setup.exe") -> um.Release:
    return um.Release(version="3.1.0", url=url, whats_new="notes")


# --- manifest ---------------------------------------------------------------

def test_a_newer_release_is_offered():
    payload = {
        "version": "3.1.0",
        "direct_download_url": "https://github.com/o/r/releases/download/v3.1.0/ImageType_Setup.exe",
        "whats_new": {"en": "hello", "ar": "مرحبا"},
    }
    parsed = um.parse_release(payload, "3.0.0", "ar")
    assert parsed.version == "3.1.0"
    assert parsed.whats_new == "مرحبا"


def test_an_older_or_equal_release_is_refused():
    payload = {"version": "3.0.0", "direct_download_url": "https://github.com/x/y.exe"}
    with pytest.raises(um.UpdateError) as error:
        um.parse_release(payload, "3.0.0")
    assert error.value.key == "msg_update_not_newer"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"version": "3.1.0"},
        {"version": "not-a-version", "direct_download_url": "https://github.com/x/y.exe"},
        {"version": "3.1.0", "direct_download_url": "http://github.com/x/y.exe"},
        {"version": "3.1.0", "direct_download_url": "https://evil.example/y.exe"},
        {"version": "3.1.0", "direct_download_url": "https://github.com.evil.example/y.exe"},
    ],
)
def test_a_manifest_that_cannot_be_trusted_is_refused(payload):
    with pytest.raises(um.UpdateError):
        um.parse_release(payload, "3.0.0")


def test_a_release_without_notes_still_parses():
    payload = {
        "version": "3.1.0",
        "direct_download_url": "https://github.com/o/r/releases/download/v3.1.0/ImageType_Setup.exe",
    }
    assert um.parse_release(payload, "3.0.0").whats_new == ""


# --- checksums --------------------------------------------------------------

def test_checksums_are_read_from_a_sha256sum_file():
    digest = "a" * 64
    parsed = um.parse_checksums(f"{digest}  ImageType_Setup.exe\n# comment\n\n")
    assert parsed == {"ImageType_Setup.exe": digest}


def test_a_matching_checksum_passes(tmp_path: Path):
    target = tmp_path / "ImageType_Setup.exe"
    target.write_bytes(pe_payload())
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    assert um.verify_checksum(target, {"ImageType_Setup.exe": digest}) == digest


def test_a_wrong_checksum_is_refused(tmp_path: Path):
    target = tmp_path / "ImageType_Setup.exe"
    target.write_bytes(pe_payload())
    with pytest.raises(um.UpdateError) as error:
        um.verify_checksum(target, {"ImageType_Setup.exe": "b" * 64})
    assert error.value.key == "msg_update_checksum_mismatch"


def test_a_missing_checksum_is_refused(tmp_path: Path):
    target = tmp_path / "ImageType_Setup.exe"
    target.write_bytes(pe_payload())
    with pytest.raises(um.UpdateError) as error:
        um.verify_checksum(target, {})
    assert error.value.key == "msg_update_checksum_missing"


# --- download ---------------------------------------------------------------

def test_a_verified_installer_is_returned(tmp_path: Path):
    body = pe_payload()
    digest = hashlib.sha256(body).hexdigest()
    url = "https://github.com/o/r/releases/download/v3.1.0/ImageType_Setup.exe"
    session = FakeSession(
        {
            url: FakeResponse(body, headers={"content-length": str(len(body))}, url=url),
            "https://github.com/o/r/releases/download/v3.1.0/checksums-windows.txt": FakeResponse(
                f"{digest}  ImageType_Setup.exe\n".encode(), url="https://github.com/c"
            ),
        }
    )
    path = um.Updater(session=session).download(release(url), dest_dir=tmp_path)
    assert path.read_bytes() == body


def test_a_file_that_does_not_match_its_checksum_is_deleted(tmp_path: Path):
    body = pe_payload()
    url = "https://github.com/o/r/releases/download/v3.1.0/ImageType_Setup.exe"
    session = FakeSession(
        {
            url: FakeResponse(body, headers={"content-length": str(len(body))}, url=url),
            "https://github.com/o/r/releases/download/v3.1.0/checksums-windows.txt": FakeResponse(
                f"{'c' * 64}  ImageType_Setup.exe\n".encode(), url="https://github.com/c"
            ),
        }
    )
    with pytest.raises(um.UpdateError):
        um.Updater(session=session).download(release(url), dest_dir=tmp_path)
    assert not (tmp_path / "ImageType_Setup.exe").exists()


def test_something_that_is_not_an_installer_is_never_kept(tmp_path: Path):
    body = b"PK\x03\x04 not a windows program"
    url = "https://github.com/o/r/releases/download/v3.1.0/ImageType_Setup.exe"
    session = FakeSession({url: FakeResponse(body, headers={"content-length": str(len(body))}, url=url)})
    with pytest.raises(um.UpdateError) as error:
        um.Updater(session=session).download(release(url), dest_dir=tmp_path)
    assert error.value.key == "msg_update_not_installer"
    assert not (tmp_path / "ImageType_Setup.exe").exists()


def test_a_redirect_off_github_is_refused(tmp_path: Path):
    body = pe_payload()
    url = "https://github.com/o/r/releases/download/v3.1.0/ImageType_Setup.exe"
    hop = FakeResponse(b"", url="https://evil.example/asset")
    response = FakeResponse(body, headers={"content-length": str(len(body))}, url=url)
    response.history = [hop]
    session = FakeSession({url: response})
    with pytest.raises(um.UpdateError) as error:
        um.Updater(session=session).download(release(url), dest_dir=tmp_path)
    assert error.value.key == "msg_update_bad_host"


def test_a_download_larger_than_the_cap_is_refused(tmp_path: Path):
    url = "https://github.com/o/r/releases/download/v3.1.0/ImageType_Setup.exe"
    session = FakeSession({url: FakeResponse(pe_payload(), headers={"content-length": "999999999"}, url=url)})
    with pytest.raises(um.UpdateError) as error:
        um.Updater(session=session, max_bytes=1024).download(release(url), dest_dir=tmp_path)
    assert error.value.key == "msg_update_too_large"


# --- versions ---------------------------------------------------------------

@pytest.mark.parametrize(
    "left,right,expected",
    [
        ("3.0.0", "3.0.0", 0),
        ("3.1", "3.0.9", 1),
        ("3.0.0", "3.0.1", -1),
        ("10.0", "9.9.9", 1),
        ("3", "3.0.0", 0),
    ],
)
def test_versions_compare_numerically(left, right, expected):
    assert um.compare_versions(left, right) == expected


def test_a_nonsense_version_does_not_crash_the_comparison():
    assert um.compare_versions("3.0.0", "not-a-version") == 1
