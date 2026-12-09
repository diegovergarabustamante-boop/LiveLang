"""Live view of the captured window with the capture region and numbered text boxes."""
from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..config import Region
from . import theme


class PreviewWidget(QWidget):
    region_selected = Signal(object)  # Region (normalized) or None if cancelled

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)
        self._image: QImage | None = None
        self._array: np.ndarray | None = None  # keeps the QImage's memory alive
        self._frozen = False
        self._boxes = []
        self._region: Region | None = None
        self._selecting = False
        self._drag_start: QPointF | None = None
        self._drag_now: QPointF | None = None
        self.placeholder = "Pick a window to capture"
        # How the game frame is scaled into the widget: "fast" (nearest pixel), "balanced" (bilinear)
        # or "high" (area-averaged downscale with OpenCV: most faithful, no shimmering on fine detail).
        self.quality = "high"
        # Unsharp-mask strength applied after the "high" downscale (0 = off). Shrinking always softens small
        # text a bit; a mild sharpen brings it back close to the original.
        self.sharpen = 0.7
        self._frame_seq = 0  # bumps on every new frame, keys the high-quality cache
        self._hq_key: tuple | None = None
        self._hq: tuple[np.ndarray, QImage] | None = None

    # ------------------------------------------------------------ data

    def set_frame(self, frame: np.ndarray, force: bool = False) -> None:
        if self._frozen and not force:
            return
        self._array = frame
        self._frame_seq += 1
        h, w = frame.shape[:2]
        self._image = QImage(frame.data, w, h, frame.strides[0], QImage.Format.Format_BGR888)
        self.update()

    def clear_frame(self, placeholder: str) -> None:
        self._image = self._array = None
        self._boxes = []
        self._frozen = False
        self.placeholder = placeholder
        self.update()

    def set_boxes(self, boxes) -> None:
        self._boxes = boxes
        self.update()

    def freeze(self, frame: np.ndarray, boxes) -> None:
        self.set_frame(frame, force=True)
        self._frozen = True
        self._boxes = boxes
        self.update()

    def unfreeze(self) -> None:
        self._frozen = False
        self._boxes = []
        self.update()

    @property
    def frozen(self) -> bool:
        return self._frozen

    def set_region(self, region: Region | None) -> None:
        self._region = region
        self.update()

    def start_selecting(self) -> None:
        self._selecting = True
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.update()

    def cancel_selecting(self) -> None:
        self._selecting = False
        self._drag_start = self._drag_now = None
        self.unsetCursor()
        self.update()

    # ------------------------------------------------------------ geometry

    def set_quality(self, quality: str) -> None:
        self.quality = quality
        self._hq_key = self._hq = None
        self.update()

    def set_sharpen(self, amount: float) -> None:
        self.sharpen = amount
        self._hq_key = self._hq = None
        self.update()

    def _hq_image(self, rect: QRectF) -> QImage | None:
        """The frame downscaled to the exact on-screen pixel size with area averaging (cached per frame
        and size). None when the preview is as big as the frame or bigger: bilinear is better there."""
        if self._array is None:
            return None
        dpr = self.devicePixelRatioF()
        tw, th = max(1, round(rect.width() * dpr)), max(1, round(rect.height() * dpr))
        if tw >= self._array.shape[1]:
            return None
        key = (self._frame_seq, tw, th)
        if self._hq_key != key:
            small = cv2.resize(self._array, (tw, th), interpolation=cv2.INTER_AREA)
            if self.sharpen > 0:
                blur = cv2.GaussianBlur(small, (0, 0), 1.0)
                small = cv2.addWeighted(small, 1 + self.sharpen, blur, -self.sharpen, 0)
            img = QImage(small.data, tw, th, small.strides[0], QImage.Format.Format_BGR888)
            img.setDevicePixelRatio(dpr)
            self._hq, self._hq_key = (small, img), key  # keep `small` alive: the QImage uses its memory
        return self._hq[1]

    def _image_rect(self) -> QRectF:
        if self._image is None:
            return QRectF()
        iw, ih = self._image.width(), self._image.height()
        scale = min(self.width() / iw, self.height() / ih)
        w, h = iw * scale, ih * scale
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def _to_widget(self, x: float, y: float, w: float, h: float) -> QRectF:
        r = self._image_rect()
        sx, sy = r.width() / self._image.width(), r.height() / self._image.height()
        return QRectF(r.x() + x * sx, r.y() + y * sy, w * sx, h * sy)

    def _norm_to_widget(self, region: Region) -> QRectF:
        r = self._image_rect()
        x, y, w, h = region
        return QRectF(r.x() + x * r.width(), r.y() + y * r.height(), w * r.width(), h * r.height())

    # ------------------------------------------------------------ mouse (region selection)

    def mousePressEvent(self, e):
        if self._selecting and e.button() == Qt.MouseButton.LeftButton and self._image is not None:
            self._drag_start = self._drag_now = e.position()
        elif self._selecting and e.button() == Qt.MouseButton.RightButton:
            self.cancel_selecting()
            self.region_selected.emit(None)

    def mouseMoveEvent(self, e):
        if self._drag_start is not None:
            self._drag_now = e.position()
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag_start is None or e.button() != Qt.MouseButton.LeftButton:
            return
        img = self._image_rect()
        sel = QRectF(self._drag_start, e.position()).normalized().intersected(img)
        self.cancel_selecting()
        if sel.width() < 8 or sel.height() < 8:
            self.region_selected.emit(None)
            return
        self.region_selected.emit(
            (
                (sel.x() - img.x()) / img.width(),
                (sel.y() - img.y()) / img.height(),
                sel.width() / img.width(),
                sel.height() / img.height(),
            )
        )

    def keyPressEvent(self, e):
        if self._selecting and e.key() == Qt.Key.Key_Escape:
            self.cancel_selecting()
            self.region_selected.emit(None)
        else:
            super().keyPressEvent(e)

    # ------------------------------------------------------------ painting

    def _paint_placeholder(self, p: QPainter) -> None:
        """Empty state: a faint neon frame with the hint text."""
        r = QRectF(self.rect()).adjusted(24, 24, -24, -24)
        p.setPen(QPen(theme.qcolor(theme.CYAN, 45), 1.5, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 14, 14)
        f = QFont(theme.HEADING_FONT)
        f.setPointSizeF(12)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_MUTED))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.placeholder)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.SURFACE))
        if self._image is None:
            self._paint_placeholder(p)
            return
        img_rect = self._image_rect()
        hq = self._hq_image(img_rect) if self.quality == "high" else None
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.quality != "fast")
        p.drawImage(img_rect, hq if hq is not None else self._image)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

        if self._region and not self._selecting:
            reg = self._norm_to_widget(self._region)
            shade = QPainterPath()
            shade.addRect(img_rect)
            inner = QPainterPath()
            inner.addRect(reg)
            p.fillPath(shade.subtracted(inner), QColor(0, 0, 0, 120))
            p.setPen(QPen(theme.qcolor(theme.CYAN, 60), 5))
            p.drawRect(reg)
            p.setPen(QPen(QColor(theme.CYAN), 1.5, Qt.PenStyle.DashLine))
            p.drawRect(reg)

        badge_font = QFont(self.font())
        badge_font.setBold(True)
        badge_font.setPointSizeF(9)
        p.setFont(badge_font)
        for box in self._boxes:
            color = QColor(box.color)
            r = self._to_widget(*box.rect).adjusted(-3, -3, 3, 3)
            p.setBrush(Qt.BrushStyle.NoBrush)
            glow = QColor(color)
            glow.setAlpha(70)
            p.setPen(QPen(glow, 6))  # soft neon halo under the outline
            p.drawRoundedRect(r, 4, 4)
            p.setPen(QPen(color, 2))
            p.drawRoundedRect(r, 4, 4)
            d = 18
            badge = QRectF(r.x() - d / 2, r.y() - d / 2, d, d)
            p.setBrush(QBrush(color))
            p.setPen(QPen(QColor(theme.BG), 1.5))
            p.drawEllipse(badge)
            p.setPen(QColor(theme.BG))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(box.num))

        if self._selecting:
            p.fillRect(img_rect, QColor(0, 0, 0, 110))
            p.setPen(QColor(theme.CYAN))
            p.drawText(
                img_rect.adjusted(0, 10, 0, 0),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                "Drag to select the area to translate  ·  Esc / right-click to cancel",
            )
            if self._drag_start is not None and self._drag_now is not None:
                p.setPen(QPen(QColor(theme.CYAN), 2))
                p.setBrush(theme.qcolor(theme.CYAN, 40))
                p.drawRect(QRectF(self._drag_start, self._drag_now).normalized())

        if self._frozen:
            p.setPen(QPen(QColor(theme.MAGENTA), 1.2))
            p.setBrush(theme.qcolor(theme.BG, 200))
            tag = QRectF(img_rect.right() - 150, img_rect.y() + 8, 142, 24)
            p.drawRoundedRect(tag, 6, 6)
            p.setPen(QColor(theme.MAGENTA))
            p.drawText(tag, Qt.AlignmentFlag.AlignCenter, "SNAPSHOT (frozen)")
