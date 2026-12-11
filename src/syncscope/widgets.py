"""Widgets próprios no padrão Kirigami/Breeze do Plasma 6, com as animações do sistema:

- NavList: barra lateral com destaque que desliza entre os itens e realce de hover suave
- AnimatedStack: troca de página com deslize + fade (como o PageRow do Kirigami)
- Card: cartão com borda/fundo que acendem suavemente no hover
- InlineMessage: aviso que abre e fecha animado (Kirigami.InlineMessage)
- Toggle: chave liga/desliga (Kirigami Switch)
- BusyIcon, Avatar, StatTile, SmoothProgress, FormLayout
"""
from __future__ import annotations

import hashlib
import time

from PySide6.QtCore import (Qt, QTimer, QRectF, QPropertyAnimation, Property, QEasingCurve, QSize,
                            QVariantAnimation, Signal, QPoint, QParallelAnimationGroup, QAbstractAnimation)
from PySide6.QtGui import QPainter, QColor, QPixmap, QFont, QPen, QFontMetrics
from PySide6.QtWidgets import (QCheckBox, QLabel, QFrame, QVBoxLayout, QHBoxLayout, QWidget, QStackedWidget,
                               QGraphicsOpacityEffect, QProgressBar, QGridLayout, QSizePolicy, QPushButton)

from .theme import C, pixmap, rgba, mix, SHORT_MS, LONG_MS


def _lerp(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t), int(a.alpha() + (b.alpha() - a.alpha()) * t))


def _alpha(col: str, a: float) -> QColor:
    c = QColor(col)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


# ================================================================ Toggle
class Toggle(QCheckBox):
    """Chave liga/desliga no estilo do Kirigami Switch."""

    def __init__(self, checked: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(40, 22)
        self._pos = 1.0 if checked else 0.0
        self._hover = 0.0
        self.setChecked(checked)
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(SHORT_MS)
        self._anim.setEasingCurve(QEasingCurve.InOutQuad)
        self._hanim = QVariantAnimation(self, duration=SHORT_MS)
        self._hanim.valueChanged.connect(self._set_hover)
        self.toggled.connect(self._animate)

    def _animate(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _set_hover(self, v) -> None:
        self._hover = float(v)
        self.update()

    def enterEvent(self, e) -> None:
        self._hanim.stop(); self._hanim.setStartValue(self._hover); self._hanim.setEndValue(1.0); self._hanim.start()

    def leaveEvent(self, e) -> None:
        self._hanim.stop(); self._hanim.setStartValue(self._hover); self._hanim.setEndValue(0.0); self._hanim.start()

    def _get(self) -> float:
        return self._pos

    def _set(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, _get, _set)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def sizeHint(self) -> QSize:
        return QSize(40, 22)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1.5, 3.5, 37, 15)
        off = QColor(C["track"])
        on = QColor(C["accent"])
        track = _lerp(off, on, self._pos)
        if not self.isEnabled():
            track = QColor(C["line"])
        border = _lerp(QColor(C["frame"]), QColor(C["accent"]), max(self._pos, self._hover))
        p.setPen(QPen(border, 1))
        p.setBrush(track)
        p.drawRoundedRect(r, 7.5, 7.5)
        x = 0.5 + self._pos * 18
        p.setPen(QPen(_lerp(QColor(C["frame"]), QColor(C["accent"]), max(self._pos, self._hover)), 1))
        p.setBrush(QColor(C["button"]) if self.isEnabled() else QColor(C["window"]))
        p.drawEllipse(QRectF(x + 0.5, 1.5, 19, 19))


# ================================================================ BusyIcon
class SpinIcon(QLabel):
    """Ícone que gira suavemente (≈60 fps, 1 volta/s) enquanto `spinning` é verdadeiro."""
    _timer: QTimer | None = None
    _instances: list = []

    def __init__(self, size: int = 18, parent=None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size + 2, size + 2)
        self.setAlignment(Qt.AlignCenter)
        self._base: QPixmap | None = None
        self._angle = 0.0
        self.spinning = False
        self._key = None

    def set_icon(self, name: str, color: str, spinning: bool = False) -> None:
        key = (name, color, spinning)
        if key == self._key:
            return
        self._key = key
        self._base = pixmap(name, color, self._size)
        self.spinning = spinning
        if spinning:
            SpinIcon._register(self)
        self._paint()

    @classmethod
    def _register(cls, w) -> None:
        if w not in cls._instances:
            cls._instances.append(w)
        if cls._timer is None:
            cls._timer = QTimer()
            cls._timer.setInterval(16)
            cls._timer.timeout.connect(cls._tick)
        if not cls._timer.isActive():
            cls._timer.start()

    @classmethod
    def _tick(cls) -> None:
        alive = []
        ang = (time.monotonic() * 360.0) % 360.0
        for w in cls._instances:
            try:
                if w.spinning:
                    w._angle = ang
                    if w.isVisible():
                        w._paint()
                    alive.append(w)
            except RuntimeError:       # widget já destruído
                continue
        cls._instances = alive
        if not alive:
            cls._timer.stop()

    def _paint(self) -> None:
        if not self._base:
            return
        if not self.spinning:
            self.setPixmap(self._base)
            return
        dpr = self._base.devicePixelRatio()
        w = self._base.width()
        out = QPixmap(w, w)
        out.fill(Qt.transparent)
        out.setDevicePixelRatio(dpr)
        p = QPainter(out)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        c = w / dpr / 2
        p.translate(c, c)
        p.rotate(self._angle)
        p.translate(-c, -c)
        p.drawPixmap(0, 0, self._base)
        p.end()
        self.setPixmap(out)


BusyIcon = SpinIcon


# ================================================================ Avatar
_AVATAR_COLORS = ["#3daee9", "#1abc9c", "#27ae60", "#9b59b6", "#e93a9a", "#f67400", "#2980b9", "#da4453"]


class Avatar(QLabel):
    """Kirigami.Avatar: círculo com iniciais e cor derivada do nome."""

    def __init__(self, size: int = 34, parent=None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)
        self.set_text("?")

    def set_text(self, name: str) -> None:
        parts = [x for x in name.replace("@", " ").replace(".", " ").split() if x]
        ini = (parts[0][0] + (parts[1][0] if len(parts) > 1 and "@" not in name else "")).upper() if parts else "?"
        col = _AVATAR_COLORS[int(hashlib.md5(name.encode()).hexdigest(), 16) % len(_AVATAR_COLORS)] \
            if parts else C["muted"]
        s = self._size
        pm = QPixmap(s * 2, s * 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(col))
        p.setPen(Qt.NoPen)
        p.drawEllipse(0, 0, s * 2, s * 2)
        f = QFont()
        f.setPixelSize(int(s * 0.78))
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(pm.rect(), Qt.AlignCenter, ini[:2])
        p.end()
        pm.setDevicePixelRatio(2)
        self.setPixmap(pm)


# ================================================================ Card
class Card(QFrame):
    """Kirigami.Card: fundo de vista, borda fina, cantos de 6 px; acende suavemente no hover."""

    def __init__(self, parent=None, hoverable: bool = True) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, False)
        self._h = 0.0
        self._hoverable = hoverable
        self._accent = None
        self._anim = QVariantAnimation(self, duration=SHORT_MS)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_h)
        self.setAutoFillBackground(False)

    def set_accent(self, color: str | None) -> None:
        self._accent = color
        self.update()

    def _set_h(self, v) -> None:
        self._h = float(v)
        self.update()

    def enterEvent(self, e) -> None:
        if self._hoverable:
            self._anim.stop(); self._anim.setStartValue(self._h); self._anim.setEndValue(1.0); self._anim.start()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        if self._hoverable:
            self._anim.stop(); self._anim.setStartValue(self._h); self._anim.setEndValue(0.0); self._anim.start()
        super().leaveEvent(e)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        bg = _lerp(QColor(C["card"]), QColor(C["card_hover"]), self._h)
        border = _lerp(QColor(C["line"]), _alpha(C["accent"], 0.75), self._h)
        # sombra discreta do Breeze
        p.setPen(Qt.NoPen)
        p.setBrush(_alpha("#000000", 0.10 if C["scheme"] == "dark" else 0.05))
        p.drawRoundedRect(r.translated(0, 1), 6, 6)
        p.setBrush(bg)
        p.setPen(QPen(border, 1))
        p.drawRoundedRect(r, 6, 6)
        if self._accent:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self._accent))
            p.drawRoundedRect(QRectF(r.left() + 0.5, r.top() + 10, 3, r.height() - 20), 1.5, 1.5)


# ================================================================ NavList
class NavList(QWidget):
    """Lista da barra lateral (como no Configurações do Sistema / Discover do Plasma 6).

    O destaque da seleção desliza até o item escolhido e o hover aparece com fade.
    """
    changed = Signal(str)
    ROW_H = 36

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self._items: list[tuple[str, str, str]] = []   # key, text, icon
        self._badges: dict[str, tuple[str, str]] = {}
        self._cur = -1
        self._hover = -1
        self._hover_a: dict[int, float] = {}
        self._sel_y = 0.0
        self._sel_anim = QVariantAnimation(self, duration=LONG_MS)
        self._sel_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._sel_anim.valueChanged.connect(self._set_sel)
        self._fade = QTimer(self)
        self._fade.setInterval(16)
        self._fade.timeout.connect(self._step_hover)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def add(self, key: str, text: str, icon_name: str) -> None:
        self._items.append((key, text, icon_name))
        self.setFixedHeight(len(self._items) * (self.ROW_H + 2))

    def set_badge(self, key: str, text: str, color: str | None = None) -> None:
        if text:
            self._badges[key] = (text, color or C["accent"])
        else:
            self._badges.pop(key, None)
        self.update()

    def current(self) -> str:
        return self._items[self._cur][0] if self._cur >= 0 else ""

    def select(self, key: str, animate: bool = True) -> None:
        idx = next((i for i, it in enumerate(self._items) if it[0] == key), -1)
        if idx < 0:
            return
        target = idx * (self.ROW_H + 2)
        if self._cur < 0 or not animate or not self.isVisible():
            self._sel_anim.stop()
            self._sel_y = target
        else:
            self._sel_anim.stop()
            self._sel_anim.setStartValue(float(self._sel_y))
            self._sel_anim.setEndValue(float(target))
            self._sel_anim.start()
        self._cur = idx
        self.update()

    def _set_sel(self, v) -> None:
        self._sel_y = float(v)
        self.update()

    def _row_at(self, y: int) -> int:
        i = int(y // (self.ROW_H + 2))
        return i if 0 <= i < len(self._items) else -1

    def mouseMoveEvent(self, e) -> None:
        h = self._row_at(int(e.position().y()))
        if h != self._hover:
            self._hover = h
            self._fade.start()

    def leaveEvent(self, e) -> None:
        self._hover = -1
        self._fade.start()

    def _step_hover(self) -> None:
        step = 16 / SHORT_MS
        busy = False
        for i in range(len(self._items)):
            a = self._hover_a.get(i, 0.0)
            t = 1.0 if i == self._hover else 0.0
            if a != t:
                a = min(t, a + step) if t > a else max(t, a - step)
                self._hover_a[i] = a
                busy = True
        if not busy:
            self._fade.stop()
        self.update()

    def mousePressEvent(self, e) -> None:
        i = self._row_at(int(e.position().y()))
        if i >= 0 and e.button() == Qt.LeftButton:
            key = self._items[i][0]
            self.select(key)
            self.changed.emit(key)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        acc = C["accent"]
        # hover
        for i, a in self._hover_a.items():
            if a > 0 and i != self._cur:
                r = QRectF(0.5, i * (self.ROW_H + 2) + 0.5, w - 1, self.ROW_H)
                p.setPen(QPen(_alpha(acc, 0.45 * a), 1))
                p.setBrush(_alpha(acc, 0.10 * a))
                p.drawRoundedRect(r, 4, 4)
        # seleção (desliza)
        if self._cur >= 0:
            r = QRectF(0.5, self._sel_y + 0.5, w - 1, self.ROW_H)
            p.setPen(QPen(_alpha(acc, 0.9), 1))
            p.setBrush(_alpha(acc, 0.26))
            p.drawRoundedRect(r, 4, 4)
        f = self.font()
        p.setFont(f)
        fm = QFontMetrics(f)
        for i, (key, text, ic) in enumerate(self._items):
            y = i * (self.ROW_H + 2)
            p.drawPixmap(10, int(y + (self.ROW_H - 18) / 2), pixmap(ic, C["text"], 18))
            p.setPen(QColor(C["text"]))
            p.drawText(QRectF(38, y, w - 48, self.ROW_H), Qt.AlignVCenter | Qt.AlignLeft, text)
            if key in self._badges:
                bt, bc = self._badges[key]
                bw = max(18, fm.horizontalAdvance(bt) + 10)
                br = QRectF(w - bw - 8, y + (self.ROW_H - 18) / 2, bw, 18)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(bc))
                p.drawRoundedRect(br, 9, 9)
                sf = QFont(f)
                sf.setPointSizeF(f.pointSizeF() * 0.85)
                sf.setWeight(QFont.DemiBold)
                p.setFont(sf)
                p.setPen(QColor("white"))
                p.drawText(br, Qt.AlignCenter, bt)
                p.setFont(f)


# ================================================================ AnimatedStack
class AnimatedStack(QStackedWidget):
    """QStackedWidget com transição de deslize + fade (Kirigami, ~250 ms OutCubic)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._overlay: QLabel | None = None
        self._group: QParallelAnimationGroup | None = None
        self.animations = True

    def slide_to(self, w: QWidget, direction: int = 1) -> None:
        if w is self.currentWidget():
            return
        if not self.animations or not self.isVisible():
            self.setCurrentWidget(w)
            return
        if self._group and self._group.state() == QAbstractAnimation.Running:
            self._group.stop()
            self._cleanup()
        self.setCurrentWidget(w)
        w.resize(self.size())
        snap = w.grab()
        ov = QLabel(self)
        ov.setPixmap(snap)
        ov.setAttribute(Qt.WA_TransparentForMouseEvents)
        ov.setStyleSheet(f"background:{C['content']};")
        ov.resize(self.size())
        eff = QGraphicsOpacityEffect(ov)
        eff.setOpacity(0.0)
        ov.setGraphicsEffect(eff)
        dx = 28 * direction
        ov.move(dx, 0)
        ov.show()
        ov.raise_()
        w.setUpdatesEnabled(False)
        self._overlay = ov
        g = QParallelAnimationGroup(self)
        a1 = QPropertyAnimation(ov, b"pos", g)
        a1.setDuration(LONG_MS)
        a1.setStartValue(QPoint(dx, 0))
        a1.setEndValue(QPoint(0, 0))
        a1.setEasingCurve(QEasingCurve.OutCubic)
        a2 = QPropertyAnimation(eff, b"opacity", g)
        a2.setDuration(LONG_MS)
        a2.setStartValue(0.0)
        a2.setEndValue(1.0)
        a2.setEasingCurve(QEasingCurve.OutCubic)
        g.addAnimation(a1)
        g.addAnimation(a2)
        g.finished.connect(self._cleanup)
        self._group = g
        g.start()

    def _cleanup(self) -> None:
        w = self.currentWidget()
        if w:
            w.setUpdatesEnabled(True)
        if self._overlay:
            self._overlay.deleteLater()
            self._overlay = None


# ================================================================ InlineMessage
class InlineMessage(QFrame):
    """Kirigami.InlineMessage: faixa colorida com ícone, texto e ação; abre/fecha animada."""

    TYPES = {"info": ("info", "accent"), "warning": ("alert", "warn"),
             "error": ("alert", "err"), "positive": ("check", "ok")}

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._kind = "info"
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 8, 8)
        lay.setSpacing(10)
        self.ic = QLabel()
        self.ic.setFixedSize(20, 20)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.btn = QPushButton()
        self.btn.setObjectName("flat")
        self.close_btn = QPushButton()
        self.close_btn.setObjectName("flat")
        self.close_btn.setFixedSize(28, 28)
        from PySide6.QtGui import QIcon
        self.close_btn.setIcon(QIcon(pixmap("x", C["text"], 14)))
        self.close_btn.clicked.connect(self.animate_hide)
        self.close_btn.hide()
        lay.addWidget(self.ic, 0, Qt.AlignVCenter)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.btn)
        lay.addWidget(self.close_btn)
        self._anim = QPropertyAnimation(self, b"maximumHeight", self)
        self._anim.setDuration(LONG_MS)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.finished.connect(self._done)
        self._hiding = False
        self.setMaximumHeight(0)
        self.hide()

    def set_message(self, kind: str, text: str, action: str = "", closable: bool = False) -> None:
        self._kind = kind
        ic, ck = self.TYPES.get(kind, self.TYPES["info"])
        col = C[ck]
        self.ic.setPixmap(pixmap(ic, col, 18))
        self.text.setText(text)
        self.btn.setText(action)
        self.btn.setVisible(bool(action))
        self.close_btn.setVisible(closable)
        self.setStyleSheet(f"InlineMessage {{ background: {mix(C['window'], col, 0.16)}; "
                           f"border: 1px solid {col}; border-radius: 5px; }}"
                           "QLabel { background: transparent; }")

    def animate_show(self) -> None:
        if self.isVisible() and not self._hiding:
            return
        self._hiding = False
        self.show()
        self.setMaximumHeight(16777215)
        target = self.sizeHint().height()
        self.setMaximumHeight(0)
        self._anim.stop()
        self._anim.setStartValue(0)
        self._anim.setEndValue(target)
        self._anim.start()

    def animate_hide(self) -> None:
        if not self.isVisible():
            return
        self._hiding = True
        self._anim.stop()
        self._anim.setStartValue(self.height())
        self._anim.setEndValue(0)
        self._anim.start()

    def _done(self) -> None:
        if self._hiding:
            self.hide()
            self._hiding = False
        else:
            self.setMaximumHeight(16777215)


# ================================================================ progresso suave
class SmoothProgress(QProgressBar):
    """Barra de progresso cujo valor desliza até o novo número em vez de pular."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setTextVisible(False)
        self._anim = QPropertyAnimation(self, b"value", self)
        self._anim.setDuration(LONG_MS)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def set_smooth(self, v: int) -> None:
        if self.maximum() == 0:
            self.setValue(v)
            return
        self._anim.stop()
        self._anim.setStartValue(self.value() if self.value() >= 0 else 0)
        self._anim.setEndValue(v)
        self._anim.start()


# ================================================================ StatTile
class StatTile(QFrame):
    def __init__(self, icon_name: str, color: str, caption: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("tile")
        self._color = color
        self._icon = icon_name
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(12)
        self.ic = QLabel()
        self.ic.setFixedSize(36, 36)
        self.ic.setAlignment(Qt.AlignCenter)
        h.addWidget(self.ic)
        v = QVBoxLayout()
        v.setSpacing(0)
        self.value = QLabel("0")
        self.value.setStyleSheet(f"font-size: 14pt; font-weight: 600; color: {C['text']}; background: transparent;")
        self.caption = QLabel(caption)
        self.caption.setStyleSheet(f"color: {C['muted']}; font-size: 9pt; background: transparent;")
        v.addWidget(self.value)
        v.addWidget(self.caption)
        h.addLayout(v, 1)
        self._paint_icon(icon_name, color)

    def _paint_icon(self, name, col) -> None:
        self.ic.setStyleSheet(f"background: {rgba(col, 0.16)}; border-radius: 6px;")
        self.ic.setPixmap(pixmap(name, col, 20))

    def set(self, value: str, caption: str | None = None, color: str | None = None,
            icon_name: str | None = None) -> None:
        self.value.setText(value)
        if caption is not None:
            self.caption.setText(caption)
        if icon_name:
            self._icon = icon_name
        if color or icon_name:
            self._paint_icon(icon_name or getattr(self, "_icon", "info"), color or self._color)


# ================================================================ FormLayout
class FormLayout(QWidget):
    """Kirigami.FormLayout: rótulos alinhados à direita, controles à esquerda, coluna centralizada."""

    def __init__(self, parent=None, max_width: int = 720) -> None:
        super().__init__(parent)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addStretch(1)
        self._box = QWidget()
        self._box.setMaximumWidth(max_width)
        self._box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        outer.addWidget(self._box, 4)
        outer.addStretch(1)
        self.g = QGridLayout(self._box)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setHorizontalSpacing(14)
        self.g.setVerticalSpacing(8)
        self.g.setColumnStretch(0, 2)
        self.g.setColumnStretch(1, 3)
        self._r = 0

    def section(self, title: str) -> None:
        if self._r:
            self.g.setRowMinimumHeight(self._r, 14)
            self._r += 1
            sep = QFrame()
            sep.setObjectName("sep")
            sep.setFixedHeight(1)
            self.g.addWidget(sep, self._r, 0, 1, 2)
            self._r += 1
        t = QLabel(title)
        t.setObjectName("h2")
        t.setAlignment(Qt.AlignCenter)
        self.g.addWidget(t, self._r, 0, 1, 2)
        self._r += 1

    def row(self, label: str, control: QWidget, help_text: str = "") -> QWidget:
        l = QLabel(label + (":" if label else ""))
        l.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.g.addWidget(l, self._r, 0, Qt.AlignRight | Qt.AlignVCenter)
        self.g.addWidget(control, self._r, 1, Qt.AlignLeft | Qt.AlignVCenter)
        self._r += 1
        if help_text:
            h = QLabel(help_text)
            h.setObjectName("small")
            h.setWordWrap(True)
            h.setContentsMargins(26 if isinstance(control, QCheckBox) else 0, 0, 0, 4)
            self.g.addWidget(h, self._r, 1)
            self._r += 1
        return l

    def widget_row(self, w: QWidget) -> None:
        self.g.addWidget(w, self._r, 1)
        self._r += 1

    def full_row(self, w: QWidget) -> None:
        self.g.addWidget(w, self._r, 0, 1, 2)
        self._r += 1


# ================================================================ compatibilidade
class SettingRow(QWidget):
    """Linha título + descrição à esquerda, controle à direita."""

    def __init__(self, title: str, desc: str, control: QWidget, parent=None) -> None:
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 6, 0, 6)
        h.setSpacing(16)
        v = QVBoxLayout()
        v.setSpacing(1)
        v.addWidget(QLabel(title))
        if desc:
            d = QLabel(desc)
            d.setObjectName("small")
            d.setWordWrap(True)
            v.addWidget(d)
        h.addLayout(v, 1)
        h.addWidget(control, 0, Qt.AlignVCenter | Qt.AlignRight)


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName("sep")
    f.setFixedHeight(1)
    return f
