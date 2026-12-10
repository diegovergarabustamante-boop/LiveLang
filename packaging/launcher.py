"""PyInstaller entry point (the package's own __main__ uses relative imports).

`LiveLang.exe --selftest OUT.txt [IMAGE]` checks the packaged OCR/translation/capture
dependencies without opening the UI and writes the result to OUT.txt.
"""
import multiprocessing
import sys


def _selftest(out_path: str, image: str | None) -> int:
    lines: list[str] = []
    ok = True
    try:
        import cv2
        import numpy as np

        from livelang.ocr import RapidOcrEngine

        img = cv2.imread(image) if image else np.full((120, 400, 3), 255, np.uint8)
        if image is None:
            cv2.putText(img, "Hello 123", (20, 80), cv2.FONT_HERSHEY_SIMPLEX, 2, (0, 0, 0), 3)
        res = RapidOcrEngine().read(img)
        lines.append(f"ocr ok: {len(res)} lines: {[l.text for l in res][:5]}")
        import ctranslate2, sentencepiece, windows_capture, win32gui  # noqa: F401, E401

        lines.append(f"imports ok (ctranslate2 {ctranslate2.__version__})")
    except Exception as e:
        ok = False
        import traceback

        lines.append("FAILED: " + traceback.format_exc())
    open(out_path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return 0 if ok else 1


RELEASES_URL = "https://github.com/diegovergarabustamante-boop/LiveLang/releases/latest"
_mutex = None


def _hold_running_mutex() -> None:
    """Named mutex held while LiveLang runs: the installer waits for it to go away before replacing files."""
    global _mutex
    try:
        import ctypes

        _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "LiveLang.Running")
    except Exception:
        pass


def _report_broken_install() -> int:
    """A bundled library failed to load: the install is damaged (interrupted update, antivirus...).
    Say so in plain words, with the fix, instead of a raw traceback; keep the details in a log file."""
    import os
    import traceback

    details = traceback.format_exc()
    log = ""
    try:
        folder = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "LiveLang")
        os.makedirs(folder, exist_ok=True)
        log = os.path.join(folder, "startup-error.log")
        with open(log, "w", encoding="utf-8") as f:
            f.write(details)
    except OSError:
        pass
    last = details.strip().splitlines()[-1] if details.strip() else "unknown error"
    text = (
        "LiveLang couldn't start because some of its files are missing or damaged.\n\n"
        "This usually happens when an update was interrupted, or when an antivirus blocked or removed a file.\n\n"
        "To fix it, download LiveLang-Setup.exe again and run it (your settings and downloaded models are kept):\n"
        f"{RELEASES_URL}\n\n"
        "If it keeps happening, add the LiveLang folder as an exception in your antivirus.\n\n"
        f"Details: {last}" + (f"\n(full report: {log})" if log else "")
    )
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "LiveLang", 0x10)  # MB_ICONERROR
    except Exception:
        print(text, file=sys.stderr)
    return 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        sys.exit(_selftest(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None))
    _hold_running_mutex()
    try:
        from livelang.__main__ import main
    except (ImportError, OSError):
        sys.exit(_report_broken_install())
    sys.exit(main())
