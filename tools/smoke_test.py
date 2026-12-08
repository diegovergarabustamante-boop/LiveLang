"""End-to-end smoke test: drives the real MainWindow against a window and saves screenshots.

Usage: python tools/smoke_test.py "<window title>" OUT_DIR [--mode battle] [--region x,y,w,h] [--snapshot]
"""
import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from livelang.__main__ import _dark_palette  # noqa: E402
from livelang.config import Settings  # noqa: E402
from livelang.ui.main_window import MainWindow  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("title")
ap.add_argument("out")
ap.add_argument("--mode", default="battle")
ap.add_argument("--region", default=None)
ap.add_argument("--src", default="ja")
ap.add_argument("--dst", default="en")
ap.add_argument("--snapshot", action="store_true")
ap.add_argument("--seconds", type=float, default=14)
args = ap.parse_args()
Path(args.out).mkdir(parents=True, exist_ok=True)

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setPalette(_dark_palette())
settings = Settings(mode=args.mode, source_lang=args.src, target_lang=args.dst, last_window_title=args.title)
if args.region:
    r = tuple(float(v) for v in args.region.split(","))
    prof = settings.profile(args.title)
    prof.story_region = prof.battle_region = r
settings.save = lambda: None  # don't touch the user's real settings
win = MainWindow(settings)
win.show()


def wait_ready():
    if win.pipeline is None:
        QTimer.singleShot(300, wait_ready)
        return
    print("ready; current window:", win.current.label() if win.current else None, flush=True)
    win.start_btn.setChecked(True)
    if args.snapshot:
        QTimer.singleShot(4000, win.take_snapshot)
    for t in (3, 7, int(args.seconds) - 1):
        QTimer.singleShot(t * 1000, lambda t=t: win.grab().save(str(Path(args.out) / f"app_{t:02d}s.png")))
    QTimer.singleShot(int(args.seconds * 1000), app.quit)


QTimer.singleShot(300, wait_ready)
app.exec()
win.close()
