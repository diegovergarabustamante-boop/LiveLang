"""Detect and (with the user's consent) install the CUDA libraries CTranslate2 needs for GPU use.

CTranslate2 (offline translation models) can only use NVIDIA GPUs, through CUDA. The pip wheel
ships the CTranslate2 side but not NVIDIA's cuBLAS, which we download into
%APPDATA%/LiveLang/cuda (~550 MB) so the app install and the system stay untouched.
Whether the GPU is actually faster depends on the model, so `models.tune_device` benchmarks it.
"""
from __future__ import annotations

import glob
import json
import os
import subprocess
import threading
import urllib.request
import zipfile
from dataclasses import dataclass
from typing import Callable

from .config import APP_DIR

LIBS_DIR = APP_DIR / "cuda"
# Pinned: the newest cuBLAS release has no Windows wheel, and ctranslate2 4.x needs CUDA 12.
PACKAGES = ("nvidia-cublas-cu12==12.9.2.10",)
DOWNLOAD_MB = 555
MIN_DRIVER = (527, 41)  # NVIDIA driver that supports CUDA 12 on Windows

_activated = False


@dataclass
class CudaStatus:
    state: str  # "no_gpu" | "old_driver" | "no_ct2" | "needs_libs" | "ready"
    gpu_name: str = ""
    driver: str = ""
    message: str = ""

    @property
    def ready(self) -> bool:
        return self.state == "ready"

    @property
    def can_install(self) -> bool:
        return self.state == "needs_libs"


def _nvidia_smi() -> tuple[str, str] | None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0 or not out.stdout.strip():
        return None
    name, _, driver = out.stdout.strip().splitlines()[0].partition(",")
    return name.strip(), driver.strip()


def activate() -> None:
    """Make the downloaded DLLs visible to this process (call before creating a CUDA translator)."""
    global _activated
    if _activated:
        return
    for b in glob.glob(str(LIBS_DIR / "nvidia" / "*" / "bin")):
        try:
            os.add_dll_directory(b)
        except OSError:
            pass
        os.environ["PATH"] = b + os.pathsep + os.environ.get("PATH", "")
    _activated = True


def _libs_present() -> bool:
    return bool(glob.glob(str(LIBS_DIR / "nvidia" / "cublas" / "bin" / "cublas64_12.dll")))


def status() -> CudaStatus:
    smi = _nvidia_smi()
    if smi is None:
        return CudaStatus("no_gpu", message="No NVIDIA GPU detected. Offline models run on the CPU "
                          "(AMD/Intel GPUs can't accelerate them).")
    name, driver = smi
    try:
        ver = tuple(int(p) for p in driver.split(".")[:2])
    except ValueError:
        ver = (0, 0)
    if ver < MIN_DRIVER:
        return CudaStatus("old_driver", name, driver, f"{name}: the NVIDIA driver ({driver}) is too old for CUDA 12. "
                          "Update it from nvidia.com to enable GPU acceleration.")
    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() < 1:
            return CudaStatus("no_ct2", name, driver, f"{name} found but this CTranslate2 build has no CUDA support.")
    except Exception:
        return CudaStatus("no_ct2", name, driver, "CTranslate2 is not installed.")
    if not _libs_present():
        return CudaStatus("needs_libs", name, driver, f"{name} detected. GPU acceleration needs NVIDIA's CUDA "
                          f"libraries (one-time download, ~{DOWNLOAD_MB} MB).")
    activate()
    return CudaStatus("ready", name, driver, f"{name}: GPU acceleration available.")


def install(on_line: Callable[[str], None], cancel: threading.Event) -> None:
    """Blocking: download the CUDA libraries into LIBS_DIR. Raises RuntimeError on failure.

    Wheels are plain zip files, so we fetch them straight from PyPI instead of running pip
    (a packaged app has no Python/pip to run).
    """
    LIBS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        for spec in PACKAGES:
            _install_wheel(spec, on_line, cancel)
    except RuntimeError:
        raise
    except Exception as e:  # network, zip, disk...
        raise RuntimeError(f"CUDA libraries could not be installed: {e}") from e
    if not _libs_present():
        raise RuntimeError("CUDA libraries could not be installed: cublas64_12.dll missing after extraction")


def _install_wheel(spec: str, on_line: Callable[[str], None], cancel: threading.Event) -> None:
    name, _, version = spec.partition("==")
    on_line(f"Looking up {name} {version} on PyPI...")
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30) as r:
        files = json.load(r)["urls"]
    wheel = next((f for f in files if f["packagetype"] == "bdist_wheel" and "win_amd64" in f["filename"]), None)
    if wheel is None:
        raise RuntimeError(f"No Windows wheel for {spec}")
    tmp = LIBS_DIR / wheel["filename"]
    total = int(wheel.get("size") or 0)
    done = 0
    last_pct = -1
    try:
        with urllib.request.urlopen(wheel["url"], timeout=30) as r, open(tmp, "wb") as out:
            while chunk := r.read(1 << 20):
                if cancel.is_set():
                    raise RuntimeError("Installation cancelled")
                out.write(chunk)
                done += len(chunk)
                pct = done * 100 // total if total else 0
                if pct != last_pct and pct % 5 == 0:
                    last_pct = pct
                    on_line(f"Downloading {wheel['filename']}: {done >> 20} / {total >> 20} MB")
        on_line("Extracting...")
        with zipfile.ZipFile(tmp) as z:
            z.extractall(LIBS_DIR)
    finally:
        tmp.unlink(missing_ok=True)
