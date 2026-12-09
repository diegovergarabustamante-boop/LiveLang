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


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        sys.exit(_selftest(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None))
    from livelang.__main__ import main

    sys.exit(main())
