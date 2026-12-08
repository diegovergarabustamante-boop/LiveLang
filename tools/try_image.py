"""Run OCR + grouping (+ optional translation) on image files, without the UI.

Usage: python tools/try_image.py [--translate] [--src ja] [--dst en] [--out DIR] IMG...
Writes an annotated copy of each image (numbered boxes) to --out.
"""
import argparse
import sys
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from livelang.ocr import RapidOcrEngine, drop_furigana, group_lines, is_translatable, joiner_for  # noqa: E402
from livelang.pipeline import color_for  # noqa: E402
from livelang.translate import GoogleFreeTranslator  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("images", nargs="+")
ap.add_argument("--translate", action="store_true")
ap.add_argument("--thorough", action="store_true")
ap.add_argument("--src", default="ja")
ap.add_argument("--dst", default="en")
ap.add_argument("--out", default="out")
args = ap.parse_args()

engine = RapidOcrEngine()
tr = GoogleFreeTranslator()
Path(args.out).mkdir(exist_ok=True)
for path in args.images:
    img = cv2.imread(path)
    engine.read(img, thorough=args.thorough)
    t = time.perf_counter()
    lines = engine.read(img, thorough=args.thorough)
    ms = (time.perf_counter() - t) * 1000
    lines = drop_furigana([l for l in lines if l.score >= 0.6])
    blocks = [b for b in group_lines(lines) if is_translatable(b.text, args.src)]
    print(f"== {path}: {len(lines)} lines -> {len(blocks)} blocks, OCR {ms:.0f} ms")
    for num, b in enumerate(blocks, 1):
        b.joiner = joiner_for(args.src)
        x, y, w, h = b.rect
        hexc = color_for(num).lstrip("#")
        bgr = tuple(int(hexc[i : i + 2], 16) for i in (4, 2, 0))
        cv2.rectangle(img, (x - 2, y - 2), (x + w + 2, y + h + 2), bgr, 2)
        cv2.putText(img, str(num), (x - 4, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.6, bgr, 2)
        line = f"  {num:>2}. {b.text}"
        if args.translate:
            line += f"   =>  {tr.translate(b.text, args.src, args.dst)}"
        print(line)
    cv2.imwrite(str(Path(args.out) / Path(path).name), img)
