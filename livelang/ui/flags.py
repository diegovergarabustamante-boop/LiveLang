"""Small flag icons for the language pickers, drawn with plain shapes (Windows can't render flag emoji).

Flags are simplified to read at ~22×15 px. Chinese is shown as script badges (简 Simplified / 繁 Traditional)
because the written variant, not a country, is what matters for translation. "auto" is a globe.
"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from . import theme

W, H = 22, 15
SCALE = 3  # drawn at 3x: sharp on high-DPI screens and when Qt scales the icon


def _star(cx: float, cy: float, r: float) -> QPolygonF:
    import math

    pts = []
    for k in range(10):
        rr = r if k % 2 == 0 else r * 0.4
        a = -math.pi / 2 + k * math.pi / 5
        pts.append(QPointF(cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return QPolygonF(pts)


def _stripes(p: QPainter, colors: list[str], vertical: bool = False, weights: list[float] | None = None) -> None:
    weights = weights or [1] * len(colors)
    total = sum(weights)
    pos = 0.0
    for c, w in zip(colors, weights):
        size = (W if vertical else H) * w / total
        r = QRectF(pos, 0, size + 0.05, H) if vertical else QRectF(0, pos, W, size + 0.05)
        p.fillRect(r, QColor(c))
        pos += size


def _draw(code: str, p: QPainter) -> None:
    if code == "ja":
        p.fillRect(QRectF(0, 0, W, H), QColor("#ffffff"))
        p.setBrush(QColor("#bc002d"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(W / 2, H / 2), 4.4, 4.4)
    elif code == "en":  # United Kingdom, simplified
        p.fillRect(QRectF(0, 0, W, H), QColor("#012169"))
        p.setPen(QPen(QColor("#ffffff"), 3.2))
        p.drawLine(QPointF(0, 0), QPointF(W, H))
        p.drawLine(QPointF(W, 0), QPointF(0, H))
        p.setPen(QPen(QColor("#c8102e"), 1.1))
        p.drawLine(QPointF(0, 0), QPointF(W, H))
        p.drawLine(QPointF(W, 0), QPointF(0, H))
        p.fillRect(QRectF(W / 2 - 2.6, 0, 5.2, H), QColor("#ffffff"))
        p.fillRect(QRectF(0, H / 2 - 2.6, W, 5.2), QColor("#ffffff"))
        p.fillRect(QRectF(W / 2 - 1.5, 0, 3, H), QColor("#c8102e"))
        p.fillRect(QRectF(0, H / 2 - 1.5, W, 3), QColor("#c8102e"))
    elif code == "es":
        _stripes(p, ["#aa151b", "#f1bf00", "#aa151b"], weights=[1, 2, 1])
    elif code == "fr":
        _stripes(p, ["#002395", "#ffffff", "#ed2939"], vertical=True)
    elif code == "de":
        _stripes(p, ["#000000", "#dd0000", "#ffce00"])
    elif code == "ru":
        _stripes(p, ["#ffffff", "#0039a6", "#d52b1e"])
    elif code == "pt":
        _stripes(p, ["#006600", "#ff0000"], vertical=True, weights=[2, 3])
        p.setPen(QPen(QColor("#ffcc00"), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(W * 0.4, H / 2), 3.4, 3.4)
    elif code == "ko":
        p.fillRect(QRectF(0, 0, W, H), QColor("#ffffff"))
        c, r = QPointF(W / 2, H / 2), 3.9
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#cd2e3a"))
        p.drawPie(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), 0, 180 * 16)
        p.setBrush(QColor("#0047a0"))
        p.drawPie(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), 180 * 16, 180 * 16)
        p.setBrush(QColor("#cd2e3a"))
        p.drawEllipse(QPointF(c.x() - r / 2, c.y()), r / 2, r / 2)
        p.setBrush(QColor("#0047a0"))
        p.drawEllipse(QPointF(c.x() + r / 2, c.y()), r / 2, r / 2)
        p.setPen(QPen(QColor("#000000"), 1.0))
        for x, y in ((3.4, 3.2), (W - 3.4, 3.2), (3.4, H - 3.2), (W - 3.4, H - 3.2)):
            for d in (-1.1, 0, 1.1):
                p.drawLine(QPointF(x - 1.6, y + d), QPointF(x + 1.6, y + d))
    elif code in ("zh-CN", "zh-TW"):
        p.fillRect(QRectF(0, 0, W, H), QColor("#de2910"))
        f = QFont("Microsoft YaHei")
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#ffde00"))
        p.drawText(QRectF(0, 0, W, H), Qt.AlignmentFlag.AlignCenter, "简" if code == "zh-CN" else "繁")
    else:  # auto-detect / unknown: a neon globe
        p.fillRect(QRectF(0, 0, W, H), QColor(theme.SURFACE_2))
        p.setPen(QPen(QColor(theme.CYAN), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        c, r = QPointF(W / 2, H / 2), 5.6
        p.drawEllipse(c, r, r)
        p.drawEllipse(c, r * 0.45, r)
        p.drawLine(QPointF(c.x() - r, c.y()), QPointF(c.x() + r, c.y()))
        p.drawLine(QPointF(c.x(), c.y() - r), QPointF(c.x(), c.y() + r))


@lru_cache(maxsize=None)
def flag_icon(code: str) -> QIcon:
    pm = QPixmap(W * SCALE, H * SCALE)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.scale(SCALE, SCALE)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, W, H), 2.5, 2.5)
    p.setClipPath(clip)
    _draw(code, p)
    p.setClipping(False)
    p.setPen(QPen(QColor(255, 255, 255, 60), 0.6))  # thin rim so white flags don't vanish on dark menus
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(0.3, 0.3, W - 0.6, H - 0.6), 2.5, 2.5)
    p.end()
    pm.setDevicePixelRatio(SCALE)
    return QIcon(pm)
