"""Quick OCR probe: run RapidOCR over images and print boxes/text/timing.

Usage: python tools/probe_ocr.py [--dml] [--lang ch|japan|en] IMG...
"""
import argparse
import time

import cv2
from rapidocr import RapidOCR

ap = argparse.ArgumentParser()
ap.add_argument("images", nargs="+")
ap.add_argument("--dml", action="store_true")
ap.add_argument("--lang", default="ch")
ap.add_argument("--version", default=None)
args = ap.parse_args()

params = {
    "Global.log_level": "warning",
    "EngineConfig.onnxruntime.use_dml": args.dml,
    "Rec.lang_type": args.lang,
}
if args.version:
    params["Rec.ocr_version"] = args.version
    params["Det.ocr_version"] = args.version
engine = RapidOCR(params=params)

for path in args.images:
    img = cv2.imread(path)
    engine(img)  # warm-up
    t = time.perf_counter()
    res = engine(img)
    dt = time.perf_counter() - t
    print(f"== {path}  {img.shape[1]}x{img.shape[0]}  {dt*1000:.0f} ms  boxes={len(res.txts or [])}")
    for txt, score in zip(res.txts or [], res.scores or []):
        print(f"  {score:.2f}  {txt}")
