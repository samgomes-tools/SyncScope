"""Tema no padrão KDE Plasma 6 (Breeze claro/escuro) + ícones vetoriais de traço fino.

O esquema (claro/escuro) e a cor de destaque são lidos do Plasma (~/.config/kdeglobals)
quando o tema está em "automático", para o app combinar com o resto da área de trabalho.
"""
from __future__ import annotations

import configparser
import os
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor
from PySide6.QtSvg import QSvgRenderer

# ------------------------------------------------------------ paletas Breeze
# Valores dos esquemas de cores "Breeze Dark" e "Breeze Light" do Plasma 6.
BREEZE = {
    "dark": {
        "window": "#202326", "view": "#141618", "header": "#292c30", "button": "#292c30",
        "text": "#fcfcfc", "muted": "#a1a9b1", "accent": "#3daee9",
        "ok": "#27ae60", "warn": "#f67400", "err": "#da4453", "link": "#1d99f3",
    },
    "light": {
        "window": "#eff0f1", "view": "#ffffff", "header": "#dee0e2", "button": "#fcfcfc",
        "text": "#232629", "muted": "#707d8a", "accent": "#3daee9",
        "ok": "#27ae60", "warn": "#f67400", "err": "#da4453", "link": "#2980b9",
    },
}

# Durações e curvas no padrão Kirigami (Units.shortDuration / longDuration)
SHORT_MS = 150
LONG_MS = 250

# Preenchido por setup_palette(); os outros módulos importam este dicionário.
C: dict[str, str] = {}
SCHEME = "dark"


def _hex(c: QColor) -> str:
    return c.name(QColor.HexRgb)


def mix(a: str, b: str, t: float) -> str:
    """Mistura a→b (t=0 → a, t=1 → b)."""
    ca, cb = QColor(a), QColor(b)
    return _hex(QColor(int(ca.red() + (cb.red() - ca.red()) * t),
                       int(ca.green() + (cb.green() - ca.green()) * t),
                       int(ca.blue() + (cb.blue() - ca.blue()) * t)))


def rgba(hexcol: str, alpha: float) -> str:
    c = QColor(hexcol)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha:.2f})"


def _kdeglobals() -> configparser.RawConfigParser | None:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    f = base / "kdeglobals"
    if not f.exists():
        return None
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    try:
        cp.read(f, encoding="utf-8")
    except (configparser.Error, OSError, UnicodeDecodeError):
        return None
    return cp


def _rgb(val: str | None) -> str | None:
    if not val:
        return None
    try:
        r, g, b = (int(x) for x in val.split(",")[:3])
        return _hex(QColor(r, g, b))
    except ValueError:
        return None


def detect_scheme() -> str:
    """'dark' ou 'light', conforme o Plasma (ou o sistema)."""
    try:
        from PySide6.QtGui import QGuiApplication
        hint = QGuiApplication.styleHints().colorScheme()
        if hint == Qt.ColorScheme.Dark:
            return "dark"
        if hint == Qt.ColorScheme.Light:
            return "light"
    except Exception:
        pass
    cp = _kdeglobals()
    if cp is not None:
        bg = _rgb(cp.get("Colors:Window", "BackgroundNormal", fallback=None))
        if bg:
            return "dark" if QColor(bg).lightness() < 128 else "light"
    return "dark"


def detect_accent() -> str | None:
    cp = _kdeglobals()
    if cp is None:
        return None
    return (_rgb(cp.get("General", "AccentColor", fallback=None))
            or _rgb(cp.get("Colors:Selection", "BackgroundNormal", fallback=None)))


def setup_palette(choice: str = "auto") -> str:
    """Monta o dicionário C. choice: auto | dark | light."""
    global SCHEME
    SCHEME = choice if choice in ("dark", "light") else detect_scheme()
    b = dict(BREEZE[SCHEME])
    acc = detect_accent()
    if acc:
        b["accent"] = acc
    dark = SCHEME == "dark"
    t, w, v = b["text"], b["window"], b["view"]
    C.clear()
    C.update(b)
    C.update({
        "scheme": SCHEME,
        # superfícies
        "side": w,
        "content": v,
        "card": mix(w, v, 0.0) if dark else "#ffffff",
        "card_hover": mix(w, b["accent"], 0.06),
        "line": mix(w, t, 0.13 if dark else 0.17),        # separadores
        "frame": mix(b["button"], t, 0.22 if dark else 0.28),  # bordas de botões/campos
        "input": v if not dark else mix(v, w, 0.35),
        "hover": rgba(b["accent"], 0.12),
        "sel": rgba(b["accent"], 0.28),
        "sel_solid": mix(w, b["accent"], 0.28),
        "bright": t,
        "accent2": b["accent"],
        "on_accent": "#ffffff",
        "menu": b["button"] if dark else "#ffffff",
        "menu_text": t,
        "disabled": mix(t, w, 0.55),
        "track": mix(v, t, 0.16 if dark else 0.14),
        "purple": "#9b59b6",
        "yellow": "#fdbc4b",
    })
    return SCHEME


def build_qss() -> str:
    c = C
    acc = c["accent"]
    return f"""
* {{ font-family: "Noto Sans", "Segoe UI", "Cantarell", sans-serif; font-size: 10pt; }}
QMainWindow, QWidget#root {{ background: {c['window']}; color: {c['text']}; }}
QWidget {{ color: {c['text']}; }}
QDialog {{ background: {c['window']}; }}
QWidget#content {{ background: {c['content']}; }}
QLabel#h1 {{ font-size: 15pt; font-weight: 400; color: {c['text']}; }}
QLabel#h2 {{ font-size: 11pt; font-weight: 600; color: {c['text']}; }}
QLabel#h3 {{ font-size: 10pt; font-weight: 600; color: {c['text']}; }}
QLabel#muted, QLabel[muted="true"] {{ color: {c['muted']}; }}
QLabel#small {{ color: {c['muted']}; font-size: 9pt; }}
QLabel#brand {{ font-size: 11pt; font-weight: 600; color: {c['text']}; }}

QFrame#sidebar {{ background: {c['side']}; border: none; border-right: 1px solid {c['line']}; }}
QFrame#header {{ background: {c['header']}; border: none; border-bottom: 1px solid {c['line']}; }}
QFrame#footer {{ background: {c['window']}; border: none; border-top: 1px solid {c['line']}; }}
QFrame#panel {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 6px; }}
QFrame#tile {{ background: {c['card']}; border: 1px solid {c['line']}; border-radius: 6px; }}
QFrame#sep {{ background: {c['line']}; border: none; }}

QPushButton {{
    background: {c['button']}; color: {c['text']}; border: 1px solid {c['frame']};
    border-radius: 5px; padding: 5px 12px; min-height: 20px;
}}
QPushButton:hover {{ border-color: {acc}; }}
QPushButton:focus {{ border-color: {acc}; }}
QPushButton:pressed, QPushButton:checked {{ background: {mix(c['button'], acc, 0.30)}; border-color: {acc}; }}
QPushButton:disabled {{ color: {c['disabled']}; border-color: {mix(c['button'], c['text'], 0.10)}; }}
QPushButton#primary {{ background: {mix(c['button'], acc, 0.22)}; border-color: {acc}; }}
QPushButton#primary:hover {{ background: {mix(c['button'], acc, 0.32)}; }}
QPushButton#primary:pressed {{ background: {mix(c['button'], acc, 0.45)}; }}
QPushButton#primary:disabled {{ background: {c['button']}; border-color: {mix(c['button'], c['text'], 0.10)}; }}
QPushButton#danger:hover {{ border-color: {c['err']}; background: {mix(c['button'], c['err'], 0.18)}; }}
QPushButton#flat, QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 5px; padding: 4px 8px; }}
QPushButton#flat:hover, QToolButton:hover {{ background: {c['hover']}; border-color: {rgba(acc, 0.55)}; }}
QPushButton#flat:pressed, QToolButton:pressed, QToolButton:checked {{ background: {c['sel']}; border-color: {acc}; }}
QPushButton#flat:disabled {{ color: {c['disabled']}; }}
QPushButton#link {{ background: transparent; border: none; color: {c['link']}; padding: 0 4px; min-height: 0; }}
QPushButton#link:hover {{ text-decoration: underline; }}
QPushButton#seg {{ border-radius: 0; padding: 5px 16px; }}
QPushButton#seg[first="true"] {{ border-top-left-radius: 5px; border-bottom-left-radius: 5px; }}
QPushButton#seg[last="true"] {{ border-top-right-radius: 5px; border-bottom-right-radius: 5px; border-left: none; }}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{
    background: {c['input']}; border: 1px solid {c['frame']}; border-radius: 5px;
    padding: 4px 7px; color: {c['text']}; selection-background-color: {acc}; selection-color: #ffffff;
    min-height: 20px;
}}
QComboBox {{ background: {c['button']}; }}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover, QPlainTextEdit:hover {{ border-color: {rgba(acc, 0.6)}; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {acc}; }}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: {c['disabled']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {c['menu']}; color: {c['menu_text']}; border: 1px solid {c['frame']};
    selection-background-color: {c['sel']}; selection-color: {c['text']}; outline: 0; padding: 3px; }}
QSpinBox {{ padding-right: 22px; }}
QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin: border; width: 20px; background: transparent; border: none; }}
QSpinBox::up-button {{ subcontrol-position: top right; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {c['hover']}; }}
QSpinBox::up-arrow {{ image: url(:/chev_up); width: 9px; height: 9px; }}
QSpinBox::down-arrow {{ image: url(:/chev_down); width: 9px; height: 9px; }}
QComboBox::down-arrow {{ image: url(:/chev_down); width: 10px; height: 10px; }}

QCheckBox, QRadioButton {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {c['frame']}; background: {c['input']}; border-radius: 3px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {acc}; }}
QCheckBox::indicator:checked {{ background: {mix(c['input'], acc, 0.18)}; border-color: {acc}; image: url(:/check); }}
QCheckBox::indicator:disabled {{ background: {c['window']}; border-color: {c['line']}; }}
QRadioButton::indicator {{ width: 16px; height: 16px; border-radius: 9px; border: 1px solid {c['frame']}; background: {c['input']}; }}
QRadioButton::indicator:checked {{ border-color: {acc}; image: url(:/dot); }}

QProgressBar {{ background: {c['track']}; border: none; border-radius: 3px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ border-radius: 3px; background: {acc}; }}

QTreeWidget, QTableWidget, QListWidget {{
    background: {c['view']}; alternate-background-color: {mix(c['view'], c['text'], 0.035)};
    border: 1px solid {c['line']}; border-radius: 5px; gridline-color: transparent; outline: 0;
}}
QTreeWidget::item, QTableWidget::item, QListWidget::item {{ padding: 5px 4px; border: none; }}
QTreeWidget::item:hover, QTableWidget::item:hover, QListWidget::item:hover {{ background: {c['hover']}; }}
QTreeWidget::item:selected, QTableWidget::item:selected, QListWidget::item:selected {{
    background: {c['sel']}; color: {c['text']}; }}
QHeaderView {{ background: {c['view']}; border: none; }}
QHeaderView::section {{ background: {c['view']}; color: {c['muted']}; border: none;
    border-bottom: 1px solid {c['line']}; border-right: 1px solid {c['line']}; padding: 5px 8px; }}
QHeaderView::section:last {{ border-right: none; }}
QTableCornerButton::section {{ background: {c['view']}; border: none; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px 1px; }}
QScrollBar::handle:vertical {{ background: {rgba(c['text'], 0.28)}; border-radius: 3px; min-height: 30px; margin: 0 1px; }}
QScrollBar::handle:vertical:hover {{ background: {acc}; margin: 0; border-radius: 3px; }}
QScrollBar:horizontal {{ background: transparent; height: 9px; margin: 1px 2px; }}
QScrollBar::handle:horizontal {{ background: {rgba(c['text'], 0.28)}; border-radius: 3px; min-width: 30px; margin: 1px 0; }}
QScrollBar::handle:horizontal:hover {{ background: {acc}; margin: 0; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QMenu {{ background: {c['menu']}; color: {c['menu_text']}; border: 1px solid {c['frame']}; padding: 4px; border-radius: 5px; }}
QMenu::item {{ padding: 5px 24px 5px 10px; border: 1px solid transparent; border-radius: 3px; }}
QMenu::item:selected {{ background: {c['sel']}; border-color: {rgba(acc, 0.7)}; }}
QMenu::item:disabled {{ color: {c['disabled']}; }}
QMenu::separator {{ height: 1px; background: {c['line']}; margin: 4px 6px; }}
QMenu::icon {{ padding-left: 6px; }}

QToolTip {{ background: {c['menu']}; color: {c['menu_text']}; border: 1px solid {c['frame']}; padding: 4px 7px; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {c['muted']}; padding: 7px 14px; border: none; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom-color: {acc}; }}
QTabBar::tab:hover {{ color: {c['text']}; background: {c['hover']}; }}
QMessageBox {{ background: {c['window']}; }}
QMessageBox QLabel {{ color: {c['text']}; }}
"""


# Ícones de traço fino no estilo Breeze (24x24). Preenchimento só onde indicado.
_SVG = {
    "folder": '<path d="M3.5 6.5a1 1 0 0 1 1-1H9l2 2h8.5a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1z"/><path d="M3.5 10h17"/>',
    "cloud": '<path d="M7 18.5h10.2a4 4 0 0 0 .6-7.95A5.6 5.6 0 0 0 7 9.6a4.45 4.45 0 0 0 0 8.9z"/>',
    "sync": '<path d="M19.5 9A7.6 7.6 0 0 0 5.6 7.4M4.5 15a7.6 7.6 0 0 0 13.9 1.6"/><path d="M5.2 3.6v4.1h4.1M18.8 20.4v-4.1h-4.1"/>',
    "up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "down": '<path d="M12 5v14M6 13l6 6 6-6"/>',
    "bi": '<path d="M7 20V5M3 9l4-4 4 4M17 4v15M13 15l4 4 4-4"/>',
    "pause": '<path d="M9 5v14M15 5v14"/>',
    "play": '<path d="M7 4.8v14.4L19 12z"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M5.5 18.5l1.7-1.7M16.8 7.2l1.7-1.7"/>',
    "activity": '<path d="M3 12h4l2.5-6 5 12 2.5-6h4"/>',
    "user": '<circle cx="12" cy="8.5" r="3.7"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.4v.2"/>',
    "diag": '<path d="M9 3.5v6.2a3 3 0 0 0 6 0V3.5M12 12.7v2.8a4.5 4.5 0 0 0 9 0v-1.7"/><circle cx="21" cy="12.2" r="1.6"/>',
    "trash": '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/>',
    "external": '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "alert": '<path d="M12 3.5L2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17v.2"/>',
    "more": '<circle cx="12" cy="5.5" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="12" cy="18.5" r="1.3"/>',
    "menu": '<path d="M4 6.5h16M4 12h16M4 17.5h16"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="1.5"/><path d="M16 8V5.5A1.5 1.5 0 0 0 14.5 4h-9A1.5 1.5 0 0 0 4 5.5v9A1.5 1.5 0 0 0 5.5 16H8"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "chev_up": '<path d="M6 15l6-6 6 6"/>',
    "chev_down": '<path d="M6 9l6 6 6-6"/>',
    "chev_right": '<path d="M9 6l6 6-6 6"/>',
    "pc": '<rect x="3" y="4.5" width="18" height="12" rx="1.5"/><path d="M8.5 20h7M12 16.5V20"/>',
    "drive": '<path d="M8.6 3.5h6.8l6 10.4-3.4 5.9H6l-3.4-5.9z"/><path d="M8.6 3.5l6 10.4H2.6M15.4 3.5L9 14.5M21.4 13.9L18 19.8"/>',
    "disk": '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M3 13.5h18"/><circle cx="17" cy="15.8" r=".6"/><path d="M6.5 15.8h5"/>',
    "usb": '<rect x="7" y="9" width="10" height="12" rx="1.5"/><path d="M9 9V3.5h6V9M10.8 5.5v1.2M13.2 5.5v1.2"/>',
    "tray": '<path d="M3.5 13.5l2.5-8h12l2.5 8v5a1 1 0 0 1-1 1h-15a1 1 0 0 1-1-1z"/><path d="M3.5 13.5h5l1 2h5l1-2h5"/>',
    "minimize": '<path d="M5 17.5h14"/><path d="M12 4.5v9M8 9.5l4 4 4-4"/>',
    "power": '<path d="M12 3.5v8"/><path d="M7 6.3a7.5 7.5 0 1 0 10 0"/>',
    "palette": '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.2 0 1.8-.9 1.4-1.9-.5-1.2.3-2.4 1.6-2.4h1.8a3.7 3.7 0 0 0 3.7-3.7C20.5 7.6 16.7 3.5 12 3.5z"/><circle cx="7.8" cy="11" r="1"/><circle cx="10.5" cy="7.5" r="1"/><circle cx="15" cy="7.8" r="1"/>',
    "bell": '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
    "shield": '<path d="M12 3.5l7.5 3v5.2c0 4.3-3.1 7.7-7.5 8.8-4.4-1.1-7.5-4.5-7.5-8.8V6.5z"/>',
    "speed": '<path d="M4.2 17a8.5 8.5 0 1 1 15.6 0"/><path d="M12 13l4-4"/><circle cx="12" cy="13" r="1.2"/>',
}
_FILLED = {"play"}


def icon(name: str, color: str | None = None, size: int = 20) -> QIcon:
    return QIcon(pixmap(name, color, size))


def pixmap(name: str, color: str | None = None, size: int = 20, stroke: float = 1.6) -> QPixmap:
    col = color or C.get("text", "#fcfcfc")
    body = _SVG.get(name, _SVG["info"])
    fill = col if name in _FILLED else "none"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{fill}" '
           f'stroke="{col}" stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    if name == "more":
        svg = svg.replace('fill="none"', f'fill="{col}"')
    ratio = 2
    pm = QPixmap(size * ratio, size * ratio)
    pm.fill(Qt.transparent)
    r = QSvgRenderer(QByteArray(svg.encode()))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, size * ratio, size * ratio))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


# Ícone do app no estilo plano do Breeze: fundo azul, nuvem branca, setas de sincronização.
APP_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
<defs>
 <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#4fc1f5"/><stop offset="1" stop-color="#1d99f3"/></linearGradient>
</defs>
<rect x="20" y="28" width="216" height="208" rx="28" fill="#1a6fae"/>
<rect x="20" y="20" width="216" height="208" rx="28" fill="url(#bg)"/>
<path d="M78 176h104a36 36 0 0 0 5-71.6A50 50 0 0 0 92 92a42 42 0 0 0-14 84z" fill="#fcfcfc"/>
<g fill="none" stroke="#1d99f3" stroke-width="11" stroke-linecap="round" stroke-linejoin="round">
 <path d="M158 132a30 30 0 0 0-54-13"/><path d="M100 104v16h16"/>
 <path d="M98 144a30 30 0 0 0 54 13"/><path d="M156 172v-16h-16"/>
</g>
</svg>"""


def _render_svg(svg: str, size: int) -> QPixmap:
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p)
    p.end()
    return pm


def app_icon() -> QIcon:
    ic = QIcon()
    for s in (16, 22, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(_render_svg(APP_ICON_SVG, s))
    return ic


def tray_pixmap(state: str, size: int = 64) -> QPixmap:
    """Ícone simbólico monocromático para a bandeja do Plasma, com emblema de estado."""
    col = C.get("text", "#fcfcfc")
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    base = pixmap("cloud", col, size // 2, 1.9)
    p.drawPixmap(0, 0, size, size, base)
    emblem = {"sync": ("sync", C["accent"]), "alert": ("alert", C["err"]),
              "pause": ("pause", C["muted"]), "check": None}.get(state)
    if emblem:
        name, ecol = emblem
        d = int(size * 0.52)
        x = y = size - d
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ecol))
        p.drawEllipse(x, y, d, d)
        inner = int(d * 0.66)
        p.drawPixmap(x + (d - inner) // 2, y + (d - inner) // 2, inner, inner,
                     pixmap(name, "#ffffff", inner // 2, 2.6))
    p.end()
    return pm


def apply_theme(app, data_dir, choice: str = "auto") -> str:
    """Define a paleta, gera as imagens auxiliares do QSS e aplica o estilo."""
    from PySide6.QtWidgets import QStyleFactory
    from PySide6.QtGui import QPalette
    scheme = setup_palette(choice)
    fusion = QStyleFactory.create("Fusion")
    if fusion:
        app.setStyle(fusion)
    pal = app.palette()
    for role, key in ((QPalette.Window, "window"), (QPalette.Base, "view"), (QPalette.Button, "button"),
                      (QPalette.WindowText, "text"), (QPalette.Text, "text"), (QPalette.ButtonText, "text"),
                      (QPalette.Highlight, "accent"), (QPalette.ToolTipBase, "menu"),
                      (QPalette.ToolTipText, "text"), (QPalette.PlaceholderText, "muted"),
                      (QPalette.Link, "link")):
        pal.setColor(role, QColor(C[key]))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    app.setPalette(pal)
    qss = build_qss()
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    for name, col, size, stroke in (("check", C["accent"], 14, 2.6), ("chev_up", C["text"], 12, 2.2),
                                    ("chev_down", C["text"], 12, 2.2)):
        f = Path(data_dir) / f"{name}-{scheme}.png"
        try:
            pixmap(name, col, size, stroke).save(str(f))
        except Exception:
            pass
        qss = qss.replace(f":/{name}", str(f))
    # ponto do botão de opção
    dot = Path(data_dir) / f"dot-{scheme}.png"
    try:
        pm = QPixmap(32, 32)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(C["accent"]))
        p.drawEllipse(9, 9, 14, 14)
        p.end()
        pm.save(str(dot))
    except Exception:
        pass
    qss = qss.replace(":/dot", str(dot))
    app.setStyleSheet(qss)
    return scheme


# paleta padrão para quem importar antes de apply_theme()
setup_palette("dark") if not C else None
