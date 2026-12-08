"""A stand-in "game" window that cycles through images, to test capture without a real game.

Usage: python tools/fake_game.py [--interval 4] IMG...
"""
import argparse
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QLabel

ap = argparse.ArgumentParser()
ap.add_argument("images", nargs="+")
ap.add_argument("--interval", type=float, default=4.0)
args = ap.parse_args()

app = QApplication(sys.argv)
label = QLabel()
label.setWindowTitle("LiveLang Test Game")
label.setAlignment(Qt.AlignmentFlag.AlignCenter)
label.setStyleSheet("background: black;")
pixmaps = [QPixmap(p) for p in args.images]
state = {"i": 0}


def show_next():
    pm = pixmaps[state["i"] % len(pixmaps)]
    label.setPixmap(pm)
    state["i"] += 1


show_next()
label.resize(pixmaps[0].width(), pixmaps[0].height())
label.show()
QTimer(label, interval=int(args.interval * 1000), timeout=show_next).start()
sys.exit(app.exec())
