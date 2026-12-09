"""Print raw OCR lines (text + box) for video frames. Usage: probe_lines.py VIDEO START END STEP"""
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from livelang.ocr import RapidOcrEngine  # noqa: E402

v, a, b, step = sys.argv[1], *map(float, sys.argv[2:5])
cap = cv2.VideoCapture(v)
eng = RapidOcrEngine()
t = a
while t < b:
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
    ok, f = cap.read()
    print(f"--- {t:.0f}s")
    for l in eng.read(f):
        print(f"  ({l.x},{l.y},{l.w},{l.h}) {l.score:.2f} {l.text!r}")
    t += step
