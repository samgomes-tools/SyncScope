"""Widgets visuais próprios: chave liga/desliga, ícone girando, avatar e blocos de resumo."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QRectF, QPropertyAnimation, Property, QEasingCurve, QSize
from PySide6.QtGui import QPainter, QColor, QPixmap, QTransform, QFont, QLinearGradient
from PySide6.QtWidgets import QCheckBox, QLabel, QFrame, QVBoxLayout, QHBoxLayout, QWidget

from .theme import C, pixmap, rgba


class Toggle(QCheckBox):
    """Chave liga/desliga animada."""

    def __init__(self, checked: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(42, 24)
        self._pos = 1.0 if checked else 0.0
        self.setChecked(checked)
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _get(self) -> float:
        return self._pos

    def _set(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, _get, _set)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def sizeHint(self) -> QSize:
        return QSize(42, 24)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 3, 40, 18)
        off, on = QColor("#0f1923"), QColor(C["accent2"])
        track = QColor(
            int(off.red() + (on.red() - off.red()) * self._pos),
            int(off.green() + (on.green() - off.green()) * self._pos),
            int(off.blue() + (on.blue() - off.blue()) * self._pos))
        if not self.isEnabled():
            track = QColor("#26313d")
        p.setPen(QColor("#3f546d") if self._pos < 0.5 else Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, 9, 9)
        x = 3 + self._pos * 20
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff") if self.isEnabled() else QColor("#6b7682"))
        p.drawEllipse(QRectF(x, 5, 14, 14))


class SpinIcon(QLabel):
    """Ícone que gira enquanto `spinning` é verdadeiro (usado no estado sincronizando)."""
    _timer: QTimer | None = None
    _instances: list = []

    def __init__(self, size: int = 18, parent=None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size + 2, size + 2)
        self.setAlignment(Qt.AlignCenter)
        self._base: QPixmap | None = None
        self._angle = 0
        self.spinning = False

    def set_icon(self, name: str, color: str, spinning: bool = False) -> None:
        self._base = pixmap(name, color, self._size)
        self._angle = 0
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
            cls._timer.setInterval(50)
            cls._timer.timeout.connect(cls._tick)
        if not cls._timer.isActive():
            cls._timer.start()

    @classmethod
    def _tick(cls) -> None:
        alive = []
        for w in cls._instances:
            try:
                if w.spinning:
                    w._angle = (w._angle + 18) % 360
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
        if not self.spinning or not self._angle:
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


class Avatar(QLabel):
    def __init__(self, size: int = 34, parent=None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)
        self.set_text("?")

    def set_text(self, name: str) -> None:
        parts = [x for x in name.replace("@", " ").replace(".", " ").split() if x]
        ini = (parts[0][0] + (parts[1][0] if len(parts) > 1 and "@" not in name else "")).upper() if parts else "?"
        s = self._size
        pm = QPixmap(s * 2, s * 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        g = QLinearGradient(0, 0, s * 2, s * 2)
        g.setColorAt(0, QColor("#06bfff"))
        g.setColorAt(1, QColor("#2d73ff"))
        p.setBrush(g)
        p.setPen(Qt.NoPen)
        p.drawEllipse(0, 0, s * 2, s * 2)
        f = QFont()
        f.setPixelSize(int(s * 0.8))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(pm.rect(), Qt.AlignCenter, ini[:2])
        p.end()
        pm.setDevicePixelRatio(2)
        self.setPixmap(pm)


class StatTile(QFrame):
    def __init__(self, icon_name: str, color: str, caption: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("tile")
        self._color = color
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 10, 14, 10)
        h.setSpacing(12)
        self.ic = QLabel()
        self.ic.setFixedSize(34, 34)
        self.ic.setAlignment(Qt.AlignCenter)
        self.ic.setStyleSheet(f"background: {rgba(color, 0.13)}; border-radius: 17px;")
        self.ic.setPixmap(pixmap(icon_name, color, 18))
        h.addWidget(self.ic)
        v = QVBoxLayout()
        v.setSpacing(0)
        self.value = QLabel("0")
        self.value.setStyleSheet("font-size: 15pt; font-weight: 700; color: white;")
        self.caption = QLabel(caption)
        self.caption.setStyleSheet(f"color: {C['muted']}; font-size: 9pt;")
        v.addWidget(self.value)
        v.addWidget(self.caption)
        h.addLayout(v, 1)

    def set(self, value: str, caption: str | None = None, color: str | None = None,
            icon_name: str | None = None) -> None:
        self.value.setText(value)
        if caption is not None:
            self.caption.setText(caption)
        if color or icon_name:
            col = color or self._color
            self.ic.setStyleSheet(f"background: {rgba(col, 0.13)}; border-radius: 17px;")
            if icon_name:
                self.ic.setPixmap(pixmap(icon_name, col, 18))


class SettingRow(QWidget):
    """Linha de configuração: título + descrição à esquerda, controle à direita."""

    def __init__(self, title: str, desc: str, control: QWidget, parent=None) -> None:
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 8, 0, 8)
        h.setSpacing(16)
        v = QVBoxLayout()
        v.setSpacing(2)
        t = QLabel(title)
        t.setStyleSheet("color: white;")
        v.addWidget(t)
        if desc:
            d = QLabel(desc)
            d.setWordWrap(True)
            d.setStyleSheet(f"color: {C['muted']}; font-size: 9pt;")
            v.addWidget(d)
        h.addLayout(v, 1)
        h.addWidget(control, 0, Qt.AlignVCenter | Qt.AlignRight)


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {C['line']};")
    return f
