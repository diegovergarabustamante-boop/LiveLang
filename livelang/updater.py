"""Check GitHub Releases for a newer LiveLang and install it with the Inno Setup installer.

Only the public GitHub API is used (no token): the repository's releases must be public.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import __version__

REPO = "diegovergarabustamante-boop/LiveLang"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
ASSET_NAME = "LiveLang-Setup.exe"
_ALLOWED_HOSTS = ("https://github.com/", "https://objects.githubusercontent.com/", "https://release-assets.githubusercontent.com/")


@dataclass
class Release:
    version: str  # "0.2.0"
    notes: str
    page_url: str
    asset_url: str | None
    asset_size: int
    sha256: str | None


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _parse(v: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", v.split("-")[0])[:4]) or (0,)


def is_newer(remote: str, local: str = __version__) -> bool:
    return _parse(remote) > _parse(local)


def fetch_latest() -> Release:
    """Blocking. Raises RuntimeError with a user-presentable message on failure."""
    req = urllib.request.Request(API_URL, headers={"Accept": "application/vnd.github+json", "User-Agent": "LiveLang-updater"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise RuntimeError("No public release found (the repository may be private).") from e
        raise RuntimeError(f"GitHub answered HTTP {e.code}.") from e
    except OSError as e:
        raise RuntimeError(f"Could not reach GitHub: {e}") from e
    asset = next((a for a in data.get("assets", []) if a.get("name") == ASSET_NAME), None)
    digest = (asset or {}).get("digest") or ""
    return Release(
        version=str(data.get("tag_name", "")).lstrip("vV"),
        notes=data.get("body") or "",
        page_url=data.get("html_url", ""),
        asset_url=asset["browser_download_url"] if asset else None,
        asset_size=int((asset or {}).get("size") or 0),
        sha256=digest.removeprefix("sha256:") if digest.startswith("sha256:") else None,
    )


def download(rel: Release, on_progress: Callable[[int, int], None], cancel: threading.Event) -> Path:
    """Blocking: download the installer to a temp file, verify its SHA-256 when GitHub provides one."""
    if not rel.asset_url or not rel.asset_url.startswith(_ALLOWED_HOSTS):
        raise RuntimeError("This release has no installer attached.")
    dest = Path(tempfile.mkdtemp(prefix="livelang-update-")) / ASSET_NAME
    h = hashlib.sha256()
    done = 0
    req = urllib.request.Request(rel.asset_url, headers={"User-Agent": "LiveLang-updater"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r, open(dest, "wb") as out:
            while chunk := r.read(1 << 20):
                if cancel.is_set():
                    raise RuntimeError("Update cancelled.")
                out.write(chunk)
                h.update(chunk)
                done += len(chunk)
                on_progress(done, rel.asset_size)
    except OSError as e:
        raise RuntimeError(f"Download failed: {e}") from e
    if rel.sha256 and h.hexdigest().lower() != rel.sha256.lower():
        dest.unlink(missing_ok=True)
        raise RuntimeError("The downloaded installer is corrupt (checksum mismatch).")
    return dest


def launch_installer(path: Path) -> None:
    """Start the installer detached; the caller must quit the app right after so files can be replaced."""
    subprocess.Popen(
        [str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/CLOSEAPPLICATIONS"],
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        close_fds=True,
    )
