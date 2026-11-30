"""Self-update of the packaged .exe from the project's GitHub releases.

Flow: `fetch_latest()` asks the GitHub API for the newest non-pre-release.
`install()` downloads the new .exe and SHA256SUMS.txt from that release,
checks the hash, renames the running .exe to `<name>.old` (Windows allows
renaming a running program, measured 2026-11-30) and moves the new one into
place. The caller then starts the new .exe and quits; the new copy deletes
the .old file with `cleanup_old()`.

The checksum protects against a broken or truncated download. It does not
protect against someone who controls the GitHub account, because the hash
comes from the same release.

Only a GET to api.github.com and the release's download URLs leave the PC,
with a User-Agent naming this app and its version.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import __version__

REPO = "pdkladykillah/lan-mic-crosstalk-suppressor"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
ISSUES_PAGE = f"https://github.com/{REPO}/issues"
GUIDE_PAGE = f"https://github.com/{REPO}/blob/main/docs/HUONG-DAN-SU-DUNG.md"
EXE_ASSET = "LanMicSuppressor.exe"
SUMS_ASSET = "SHA256SUMS.txt"
# For testing against a local server only. When set, plain http is allowed.
URL_OVERRIDE_ENV = "LMCS_UPDATE_URL"
USER_AGENT = f"lan-mic-crosstalk-suppressor/{__version__}"


class UpdateError(Exception):
    """`code` is an i18n key when the reason is known, else "update.failed"."""

    def __init__(self, reason: str, code: str = "update.failed") -> None:
        super().__init__(reason)
        self.code = code


@dataclass(frozen=True)
class Release:
    version: tuple[int, ...]
    tag: str
    exe_url: str
    sums_url: str
    page_url: str

    @property
    def version_text(self) -> str:
        return ".".join(str(part) for part in self.version)


def parse_version(text: str) -> tuple[int, ...] | None:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", text.strip())
    return tuple(int(part) for part in match.groups()) if match else None


CURRENT_VERSION = parse_version(__version__) or (0, 0, 0)


def is_frozen() -> bool:
    """True inside the PyInstaller .exe, the only build that can replace itself."""
    return bool(getattr(sys, "frozen", False))


def api_url() -> str:
    return os.environ.get(URL_OVERRIDE_ENV) or API_URL


def _check_scheme(url: str) -> None:
    if url.startswith("https://") or (os.environ.get(URL_OVERRIDE_ENV) and url.startswith("http://")):
        return
    raise UpdateError(f"refusing to download from {url!r}")


def pick_release(data: dict, current: tuple[int, ...] = CURRENT_VERSION) -> Release | None:
    """The release described by the API JSON, if it is newer and complete."""
    if data.get("draft") or data.get("prerelease"):
        return None
    version = parse_version(str(data.get("tag_name", "")))
    if version is None or version <= current:
        return None
    assets = {asset.get("name"): asset.get("browser_download_url") for asset in data.get("assets", [])}
    if not assets.get(EXE_ASSET) or not assets.get(SUMS_ASSET):
        return None
    return Release(version, data["tag_name"], assets[EXE_ASSET], assets[SUMS_ASSET], data.get("html_url") or RELEASES_PAGE)


def _open(url: str, timeout: float):
    _check_scheme(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    return urllib.request.urlopen(request, timeout=timeout)


def fetch_latest(current: tuple[int, ...] = CURRENT_VERSION, timeout: float = 5.0) -> Release | None:
    """Newer release or None. Raises UpdateError when GitHub cannot be reached."""
    try:
        with _open(api_url(), timeout) as response:
            data = json.loads(response.read(1_000_000).decode("utf-8"))
    except UpdateError:
        raise
    except Exception as exc:  # network down, DNS, HTTP error, bad JSON
        raise UpdateError(str(getattr(exc, "reason", exc))) from exc
    return pick_release(data, current) if isinstance(data, dict) else None


def parse_sums(text: str, name: str = EXE_ASSET) -> str | None:
    """SHA-256 for `name` from `sha256sum`-style lines ("<hex>  <name>")."""
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and parts[1].lstrip("*") == name and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            return parts[0].lower()
    return None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, dest: Path, progress=None, timeout: float = 30.0) -> None:
    """Stream `url` into `dest`. `progress(fraction)` is called as data arrives."""
    with _open(url, timeout) as response, open(dest, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while chunk := response.read(1 << 16):
            out.write(chunk)
            done += len(chunk)
            if progress is not None and total:
                progress(min(done / total, 1.0))


def old_path(exe_path: Path) -> Path:
    return exe_path.with_name(exe_path.name + ".old")


def new_path(exe_path: Path) -> Path:
    return exe_path.with_name(exe_path.name + ".new")


def swap_executable(exe_path: Path, new_exe: Path) -> None:
    """Put `new_exe` where `exe_path` is; the running file becomes `.old`."""
    old = old_path(exe_path)
    if old.exists():
        old.unlink()  # left over from an earlier update; fails if still running
    exe_path.rename(old)
    try:
        new_exe.rename(exe_path)
    except OSError:
        old.rename(exe_path)  # put the working program back
        raise


def install(release: Release, exe_path: Path, progress=None, timeout: float = 30.0) -> None:
    """Download, verify and swap in `release`. Raises UpdateError."""
    folder = exe_path.parent
    if not os.access(folder, os.W_OK):
        raise UpdateError("folder is read-only", code="update.not_writable")
    staged = new_path(exe_path)
    try:
        with _open(release.sums_url, timeout) as response:
            expected = parse_sums(response.read(100_000).decode("utf-8", errors="replace"))
        if expected is None:
            raise UpdateError(f"{SUMS_ASSET} has no line for {EXE_ASSET}")
        download(release.exe_url, staged, progress, timeout)
        if sha256_file(staged) != expected:
            staged.unlink(missing_ok=True)
            raise UpdateError("checksum mismatch", code="update.verify_failed")
        swap_executable(exe_path, staged)
    except UpdateError:
        raise
    except PermissionError as exc:
        staged.unlink(missing_ok=True)
        raise UpdateError(str(exc), code="update.not_writable") from exc
    except Exception as exc:
        staged.unlink(missing_ok=True)
        raise UpdateError(str(getattr(exc, "reason", exc))) from exc


def cleanup_old(exe_path: Path, attempts: int = 10, delay_s: float = 0.5) -> bool:
    """Delete `<exe>.old` once the previous process has let go of it."""
    old = old_path(exe_path)
    for _ in range(attempts):
        if not old.exists():
            return True
        try:
            old.unlink()
            return True
        except OSError:
            time.sleep(delay_s)
    return False


def restart(exe_path: Path) -> None:
    """Start the (new) program detached from this one."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(exe_path)], close_fds=True, creationflags=flags)
