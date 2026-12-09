"""Subtle motion for the neon theme: animated tooltips, hover glow, fade-ins and a "running" pulse.

All of it is short (theme.FAST_MS / NORMAL_MS) and cheap: effects are attached only while they animate
where possible, so a chat with hundreds of messages doesn't keep hundreds of graphics effects alive.
"""
from __future__ import annotations

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRectF,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import QCursor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from . import theme


# ------------------------------------------------------------------ tooltip
class NeonToolTip(QWidget):
    """Frameless rounded tooltip with a cyan edge that fades and slides in. One shared instance."""

    _instance: "NeonToolTip | None" = None

    @classmethod
    def instance(cls) -> "NeonToolTip":
        if cls._instance is None:
            cls._instance = NeonToolTip()
        return cls._instance

    def __init__(self):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setStyleSheet(f"color: {theme.TEXT}; font-size: 9pt; background: transparent;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 10)
        lay.addWidget(self.label)
        self._target: QWidget | None = None
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(theme.FAST_MS)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(theme.FAST_MS + 40)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.finished.connect(self._after_fade)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        p.fillPath(path, theme.qcolor(theme.SURFACE_2, 245))
        p.setPen(QPen(theme.qcolor(theme.CYAN, 70), 3))  # soft outer glow
        p.drawPath(path)
        p.setPen(QPen(theme.qcolor(theme.CYAN, 200), 1))
        p.drawPath(path)
        p.fillRect(QRectF(r.left() + 10, r.top(), 26, 2), theme.qcolor(theme.MAGENTA))  # small magenta tab

    def show_for(self, target: QWidget, text: str, anchor: QPoint | None = None) -> None:
        if not text:
            return
        self._target = target
        self.label.setText(text)
        width = min(420, max(140, self.label.fontMetrics().horizontalAdvance(text.split("\n")[0]) + 30))
        self.label.setFixedWidth(width - 24)
        self.adjustSize()
        pos = (anchor or QCursor.pos()) + QPoint(14, 18)
        screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        if pos.x() + self.width() > area.right():
            pos.setX(max(area.left(), area.right() - self.width()))
        if pos.y() + self.height() > area.bottom():
            pos.setY(max(area.top(), pos.y() - self.height() - 30))
        self._fade.stop()
        self._slide.stop()
        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.move(pos + QPoint(0, 6))
            self.show()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(1.0)
        self._slide.setStartValue(self.pos())
        self._slide.setEndValue(pos)
        self._fade.start()
        self._slide.start()

    def hide_for(self, target: QWidget | None = None) -> None:
        if not self.isVisible() or (target is not None and target is not self._target):
            return
        self._target = None
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _after_fade(self) -> None:
        if self._fade.endValue() == 0.0:
            self.hide()


class ToolTipFilter(QObject):
    """App-wide: replaces Qt's plain tooltips with NeonToolTip and hides it when the pointer leaves."""

    def eventFilter(self, obj, event) -> bool:
        et = event.type()
        if et == QEvent.Type.ToolTip and isinstance(obj, QWidget):
            text = obj.toolTip()
            if text:
                NeonToolTip.instance().show_for(obj, text, event.globalPos())
            else:
                NeonToolTip.instance().hide_for()
            return True
        if et in (QEvent.Type.Leave, QEvent.Type.MouseButtonPress, QEvent.Type.Hide, QEvent.Type.Wheel):
            if isinstance(obj, QWidget):
                NeonToolTip.instance().hide_for(obj)
        elif et == QEvent.Type.ApplicationDeactivate:
            NeonToolTip.instance().hide_for()
        return False


# ------------------------------------------------------------------ hover glow
class HoverGlow(QObject):
    """Soft neon glow that grows while the pointer is over a button (and while it has keyboard focus)."""

    def __init__(self, widget: QWidget, color: str = theme.CYAN, radius: float = 18):
        super().__init__(widget)
        self.widget = widget
        self.color = color
        self.radius = radius
        self._effect: QGraphicsDropShadowEffect | None = None
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(theme.FAST_MS + 50)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._apply)
        self._anim.finished.connect(self._done)
        widget.installEventFilter(self)

    def _ensure_effect(self) -> QGraphicsDropShadowEffect:
        if self._effect is None:
            self._effect = QGraphicsDropShadowEffect(self.widget)
            self._effect.setOffset(0, 0)
            self._effect.setBlurRadius(0)
            self._effect.setColor(theme.qcolor(self.color, 0))
            self.widget.setGraphicsEffect(self._effect)
        return self._effect

    def _apply(self, t: float) -> None:
        if self._effect is None:
            return
        self._effect.setBlurRadius(self.radius * t)
        self._effect.setColor(theme.qcolor(self.color, int(170 * t)))

    def _done(self) -> None:
        if self._anim.endValue() == 0.0 and self._effect is not None:
            self.widget.setGraphicsEffect(None)  # no effect at rest: crisp text, no offscreen rendering
            self._effect = None

    def _go(self, end: float) -> None:
        start = self._anim.currentValue() if self._anim.state() == QAbstractAnimation.State.Running else (
            0.0 if self._effect is None else self._effect.blurRadius() / self.radius)
        self._anim.stop()
        if end > 0:
            self._ensure_effect()
        self._anim.setStartValue(float(start or 0.0))
        self._anim.setEndValue(end)
        self._anim.start()

    def eventFilter(self, obj, event) -> bool:
        et = event.type()
        if et == QEvent.Type.Enter and self.widget.isEnabled():
            self._go(1.0)
        elif et in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.EnabledChange):
            if et != QEvent.Type.EnabledChange or not self.widget.isEnabled():
                self._go(0.0)
        return False


def glow_on_hover(widget: QWidget, color: str = theme.CYAN, radius: float = 18) -> HoverGlow:
    return HoverGlow(widget, color, radius)


# ------------------------------------------------------------------ pulse (e.g. Start while running)
class Pulse(QObject):
    """Slow breathing glow, used to show that something is running. start() / stop()."""

    def __init__(self, widget: QWidget, color: str = theme.MAGENTA, period_ms: int = 1600):
        super().__init__(widget)
        self.widget = widget
        self.color = color
        self._effect: QGraphicsDropShadowEffect | None = None
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(period_ms)
        self._anim.setStartValue(0.0)
        self._anim.setKeyValueAt(0.5, 1.0)
        self._anim.setEndValue(0.0)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._apply)

    def _apply(self, t: float) -> None:
        if self._effect is not None:
            self._effect.setBlurRadius(8 + 16 * t)
            self._effect.setColor(theme.qcolor(self.color, int(90 + 120 * t)))

    def start(self) -> None:
        if self._effect is None:
            self._effect = QGraphicsDropShadowEffect(self.widget)
            self._effect.setOffset(0, 0)
            self.widget.setGraphicsEffect(self._effect)
        self._anim.start()

    def stop(self) -> None:
        self._anim.stop()
        if self._effect is not None:
            self.widget.setGraphicsEffect(None)
            self._effect = None

    @property
    def running(self) -> bool:
        return self._effect is not None


# ------------------------------------------------------------------ fade in
def fade_in(widget: QWidget, duration_ms: int = theme.NORMAL_MS) -> None:
    """Fades a newly added widget in; the opacity effect is removed afterwards (keeps text crisp)."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration_ms)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def done() -> None:
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)

    anim.finished.connect(done)
    anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)


def install(app: QApplication) -> None:
    """App-wide pieces: the animated tooltip."""
    f = ToolTipFilter(app)
    app.installEventFilter(f)
    app._livelang_tooltip_filter = f  # keep a reference


def text_glow(widget: QWidget, color: str = theme.CYAN, radius: float = 14, alpha: int = 150) -> None:
    """Static soft glow behind a heading."""
    eff = QGraphicsDropShadowEffect(widget)
    eff.setOffset(0, 0)
    eff.setBlurRadius(radius)
    eff.setColor(theme.qcolor(color, alpha))
    widget.setGraphicsEffect(eff)

