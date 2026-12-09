"""Line icons for the action bar, drawn with shapes (no icon fonts or third-party art).

Each icon has two colours: Off (idle) and On (checked), so a checked toggle can show a dark icon on a
bright fill.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from . import theme

SIZE = 18
SCALE = 3


def _pen(color: str, width: float = 1.6) -> QPen:
    return QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def _story(p: QPainter, color: str) -> None:
    """Speech bubble with two text lines: dialogue."""
    p.setPen(_pen(color))
    path = QPainterPath()
    path.addRoundedRect(QRectF(2, 3, 14, 9.5), 3, 3)
    p.drawPath(path)
    p.drawPolyline([QPointF(5.5, 12.5), QPointF(4.5, 15.5), QPointF(8.5, 12.5)])
    p.drawLine(QPointF(5, 6.5), QPointF(13, 6.5))
    p.drawLine(QPointF(5, 9.2), QPointF(10.5, 9.2))


def _battle(p: QPainter, color: str) -> None:
    """Two crossed swords: combat."""
    p.setPen(_pen(color))
    for flip in (False, True):
        p.save()
        if flip:
            p.translate(SIZE, 0)
            p.scale(-1, 1)
        p.drawLine(QPointF(3, 3), QPointF(12.5, 12.5))          # blade
        p.drawLine(QPointF(3, 3), QPointF(5.5, 3.2))            # tip
        p.drawLine(QPointF(10.2, 14.2), QPointF(14.2, 10.2))    # guard
        p.drawLine(QPointF(13, 13), QPointF(15.5, 15.5))        # grip
        p.restore()


def _snapshot(p: QPainter, color: str) -> None:
    """Viewfinder corners around a lens: capture this frame."""
    p.setPen(_pen(color))
    for x, y, dx, dy in ((2, 2, 1, 1), (16, 2, -1, 1), (2, 16, 1, -1), (16, 16, -1, -1)):
        p.drawLine(QPointF(x, y), QPointF(x + 4 * dx, y))
        p.drawLine(QPointF(x, y), QPointF(x, y + 4 * dy))
    p.drawEllipse(QPointF(9, 9), 3.6, 3.6)
    p.setBrush(QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPointF(9, 9), 1.3, 1.3)


_DRAW = {"story": _story, "battle": _battle, "snapshot": _snapshot}


def _pixmap(name: str, color: str) -> QPixmap:
    pm = QPixmap(SIZE * SCALE, SIZE * SCALE)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(SCALE, SCALE)
    _DRAW[name](p, color)
    p.end()
    pm.setDevicePixelRatio(SCALE)
    return pm


def icon(name: str, off: str = theme.TEXT_MUTED, on: str = theme.BG, disabled: str = theme.TEXT_DIM) -> QIcon:
    ic = QIcon()
    ic.addPixmap(_pixmap(name, off), QIcon.Mode.Normal, QIcon.State.Off)
    ic.addPixmap(_pixmap(name, on), QIcon.Mode.Normal, QIcon.State.On)
    ic.addPixmap(_pixmap(name, off), QIcon.Mode.Active, QIcon.State.Off)
    ic.addPixmap(_pixmap(name, on), QIcon.Mode.Active, QIcon.State.On)
    ic.addPixmap(_pixmap(name, disabled), QIcon.Mode.Disabled, QIcon.State.Off)
    return ic


def pixmap(name: str, color: str) -> QPixmap:
    return _pixmap(name, color)
