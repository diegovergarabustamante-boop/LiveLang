"""Play a video in real time through the real Pipeline (fake capture source) and log results.

Usage: python tools/video_test.py VIDEO --mode battle|story START END [--out DIR]
START/END are mm:ss. Output: log lines "video-time  latency  #num  source => translation"
and a few annotated frames in --out.
"""
import argparse
import sys
import threading
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QCoreApplication  # noqa: E402

from livelang.config import CACHE_PATH  # noqa: E402,F401
from livelang.ocr import RapidOcrEngine  # noqa: E402
from livelang.pipeline import Pipeline  # noqa: E402
from livelang.translate import TranslationCache, build_translator  # noqa: E402


def secs(s: str) -> float:
    m, s = s.split(":")
    return int(m) * 60 + float(s)


class VideoSource:
    """Looks like WindowSource, but serves frames of a video according to the wall clock."""

    def __init__(self, path, start, end):
        self.cap = cv2.VideoCapture(path)
        self.start, self.end = start, end
        self.t0 = time.monotonic()
        self.closed = False
        self.error = None
        self._last_pos = -1.0
        self._frame = None
        self.cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000)

    def vt(self) -> float:
        return self.start + time.monotonic() - self.t0

    def latest(self):
        vt = self.vt()
        if vt >= self.end:
            self.closed = True
            return None, 0.0
        # advance sequentially to the frame matching the clock (drop frames if we're behind)
        while self._last_pos < vt:
            ok, f = self.cap.read()
            if not ok:
                self.closed = True
                return None, 0.0
            self._frame = f
            self._last_pos = self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        return self._frame, time.monotonic()

    def stop(self):
        self.closed = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("start")
    ap.add_argument("end")
    ap.add_argument("--mode", default="battle")
    ap.add_argument("--out", default="out_video")
    ap.add_argument("--provider", default="DmlExecutionProvider")
    ap.add_argument("--device", default="cpu", help="cpu|cuda for the offline model")
    ap.add_argument("--offline", default="", help="offline model id to use first (e.g. opus-ja-en)")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    app = QCoreApplication([])
    try:
        engine = RapidOcrEngine(args.provider)
    except Exception:
        engine = RapidOcrEngine()
    pipe = Pipeline(engine, build_translator(lambda m: print("NOTICE", m, flush=True), lambda: args.offline, lambda: bool(args.offline), lambda _id: args.device), TranslationCache(out / "cache.json"))
    pipe.mode = args.mode
    pipe.translating = True
    src = VideoSource(args.video, secs(args.start), secs(args.end))
    pipe.reset()

    born: dict[int, tuple[float, int, str]] = {}
    lock = threading.Lock()
    stats = {"ocr": [], "shots": 0, "last_shot": -99.0}

    def on_msg(item, snap):
        with lock:
            born[item.msg_id] = (time.monotonic(), item.num, item.text)

    def on_tr(mid, text, err):
        with lock:
            t, num, srctext = born.get(mid, (time.monotonic(), 0, "?"))
        lat = time.monotonic() - t
        vt = src.vt()
        print(f"{int(vt // 60)}:{vt % 60:04.1f}  +{lat:.1f}s  #{num}  {srctext!r} => {text!r}{' [ERR]' if err else ''}", flush=True)

    def on_status(s):
        if s.startswith("OCR "):
            stats["ocr"].append(float(s.split()[1]))
        else:
            print("STATUS", s, flush=True)

    last_frame = {}

    def on_frame(f):
        last_frame["f"] = f

    def on_boxes(items, _snap):
        f = last_frame.get("f")
        vt = src.vt()
        if f is None or not items or vt - stats["last_shot"] < 8:
            return
        stats["last_shot"] = vt
        img = f.copy()
        for it in items:
            x, y, w, h = it.rect
            cv2.rectangle(img, (x, y), (x + w, y + h), (255, 0, 255), 2)
            cv2.putText(img, str(it.num), (x, max(12, y - 4)), 0, 0.7, (255, 0, 255), 2)
        name = f"{args.mode}_{int(vt // 60)}m{int(vt % 60):02d}.jpg"
        cv2.imwrite(str(out / name), img)

    pipe.message_added.connect(on_msg)
    pipe.translation_ready.connect(on_tr)
    pipe.status.connect(on_status)
    pipe.frame_ready.connect(on_frame)
    pipe.boxes_ready.connect(on_boxes)
    pipe.set_source(src)
    src.t0 = time.monotonic()
    pipe.start()
    while not src.closed:
        app.processEvents()
        time.sleep(0.02)
    end = time.monotonic() + 3
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)
    pipe.stop()
    print("frames_seen", last_frame.keys(), "ocr", len(stats["ocr"]))
    o = sorted(stats["ocr"])
    if o:
        print(f"OCR runs={len(o)} median={o[len(o)//2]:.0f}ms p90={o[int(len(o)*.9)]:.0f}ms max={o[-1]:.0f}ms")


main()
