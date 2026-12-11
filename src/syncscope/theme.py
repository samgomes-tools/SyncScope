"""Tema escuro azul da linha Scope + ícones vetoriais desenhados à mão."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer

C = {
    "bg": "#1b2838",
    "bg2": "#16202d",
    "side": "#171d25",
    "card": "#202d3d",
    "card_hi": "#2a3a4f",
    "line": "#2e3f54",
    "text": "#c7d5e0",
    "bright": "#ffffff",
    "muted": "#8f98a0",
    "accent": "#66c0f4",
    "accent2": "#1a9fff",
    "ok": "#79c142",
    "warn": "#e5b143",
    "err": "#e2534b",
    "menu": "#3d4450",
    "menu_text": "#dcdedf",
}

QSS = f"""
* {{ font-family: "Noto Sans", "Segoe UI", "Cantarell", sans-serif; font-size: 10pt; }}
QMainWindow, QWidget#root {{ background: {C['bg']}; color: {C['text']}; }}
QWidget {{ color: {C['text']}; }}
QDialog {{ background: {C['bg']}; }}
QLabel#h1 {{ font-size: 17pt; font-weight: 600; color: {C['bright']}; }}
QLabel#h2 {{ font-size: 12pt; font-weight: 600; color: {C['bright']}; }}
QLabel#muted, QLabel[muted="true"] {{ color: {C['muted']}; }}
QLabel#brand {{ font-size: 13pt; font-weight: 700; color: {C['bright']}; letter-spacing: 1px; }}

QFrame#sidebar {{ background: {C['side']}; border-right: 1px solid #0e141b; }}
QPushButton#nav {{
    text-align: left; padding: 9px 14px; border: none; border-radius: 3px;
    color: {C['muted']}; background: transparent; font-size: 10.5pt;
}}
QPushButton#nav:hover {{ color: {C['bright']}; background: #1f2a37; }}
QPushButton#nav:checked {{ color: {C['bright']}; background: {C['card_hi']};
    border-left: 3px solid {C['accent']}; padding-left: 11px; }}

QFrame#header {{ background: {C['bg2']}; border-bottom: 1px solid #0e141b; }}
QFrame#card {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #223146, stop:1 {C['card']});
    border: 1px solid {C['line']}; border-left: 3px solid #3a4b61; border-radius: 6px; }}
QFrame#card:hover {{ border-color: #3d5573; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #273a52, stop:1 #24344a); }}
QFrame#card[state="ok"] {{ border-left-color: {C['ok']}; }}
QFrame#card[state="sync"] {{ border-left-color: {C['accent']}; }}
QFrame#card[state="err"] {{ border-left-color: {C['err']}; }}
QFrame#card[state="warn"] {{ border-left-color: {C['warn']}; }}
QFrame#tile {{ background: {C['bg2']}; border: 1px solid {C['line']}; border-radius: 6px; }}
QFrame#acctbox {{ background: #1c2632; border: 1px solid #263444; border-radius: 6px; }}
QPushButton#link {{ background: transparent; border: none; color: {C['accent']}; padding: 0 4px;
    font-weight: 600; text-decoration: underline; }}
QPushButton#link:hover {{ color: white; }}
QFrame#panel {{ background: {C['bg2']}; border: 1px solid {C['line']}; border-radius: 6px; }}

QPushButton {{
    background: #2f3d4f; color: {C['text']}; border: 1px solid #3a4b61;
    border-radius: 3px; padding: 6px 14px;
}}
QPushButton:hover {{ background: #3b4d63; color: {C['bright']}; }}
QPushButton:pressed {{ background: #26323f; }}
QPushButton:disabled {{ color: #5c6773; background: #232e3a; border-color: #2b3746; }}
QPushButton#primary {{
    color: white; border: none; font-weight: 600;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #06bfff, stop:1 #2d73ff);
}}
QPushButton#primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3fd0ff, stop:1 #4f8bff);
}}
QPushButton#primary:disabled {{ background: #2b4a66; color: #9fb3c5; }}
QPushButton#danger {{ background: #4a2a2c; border-color: #6a3337; color: #f0c2bf; }}
QPushButton#danger:hover {{ background: #63302f; }}
QToolButton {{ background: transparent; border: none; border-radius: 3px; padding: 4px; }}
QToolButton:hover {{ background: #33445a; }}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {{
    background: #0f1923; border: 1px solid #304256; border-radius: 3px;
    padding: 5px 7px; color: {C['bright']}; selection-background-color: {C['accent2']};
}}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {C['accent']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {C['menu']}; color: {C['menu_text']};
    selection-background-color: {C['menu_text']}; selection-color: #171d25; border: none; outline: 0; }}
QSpinBox {{ padding-right: 22px; min-height: 18px; }}
QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin: border; width: 20px; background: #1d2a38;
    border: none; border-left: 1px solid #304256; }}
QSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 3px; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: 3px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: #2a3a4f; }}
QSpinBox::up-arrow {{ image: url(:/chev_up); width: 9px; height: 9px; }}
QSpinBox::down-arrow {{ image: url(:/chev_down); width: 9px; height: 9px; }}
QComboBox::down-arrow {{ image: url(:/chev_down); width: 10px; height: 10px; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid #3f546d; background: #0f1923; border-radius: 2px; }}
QCheckBox::indicator:checked {{ background: {C['accent2']}; border-color: {C['accent2']};
    image: url(:/check); }}
QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 1px solid #3f546d; background: #0f1923; }}
QRadioButton::indicator:checked {{ background: {C['accent2']}; border: 3px solid #0f1923; }}

QProgressBar {{ background: #0f1923; border: none; border-radius: 2px; height: 6px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ border-radius: 2px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #06bfff, stop:1 #2d73ff); }}

QTreeWidget, QTableWidget, QListWidget {{
    background: {C['bg2']}; alternate-background-color: #1a2533; border: 1px solid {C['line']};
    border-radius: 3px; gridline-color: transparent; outline: 0;
}}
QTreeWidget::item, QTableWidget::item, QListWidget::item {{ padding: 5px 4px; border: none; }}
QTreeWidget::item:selected, QTableWidget::item:selected, QListWidget::item:selected {{
    background: {C['card_hi']}; color: {C['bright']}; }}
QTreeWidget::item:hover, QTableWidget::item:hover {{ background: #223044; }}
QHeaderView::section {{ background: {C['side']}; color: {C['muted']}; border: none;
    border-bottom: 1px solid {C['line']}; padding: 6px; font-weight: 600; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3a4a5e; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: #4c6079; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #3a4a5e; border-radius: 4px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QMenu {{ background: {C['menu']}; color: {C['menu_text']}; border: none; padding: 4px 0; }}
QMenu::item {{ padding: 6px 26px 6px 14px; }}
QMenu::item:selected {{ background: {C['menu_text']}; color: #171d25; }}
QMenu::item:disabled {{ color: #7d8590; }}
QMenu::separator {{ height: 1px; background: #4e5663; margin: 4px 8px; }}
QMenu::icon {{ padding-left: 8px; }}

QToolTip {{ background: {C['menu']}; color: {C['menu_text']}; border: none; padding: 5px 8px; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {C['muted']}; padding: 8px 14px; border: none;
    border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {C['bright']}; border-bottom-color: {C['accent']}; }}
QTabBar::tab:hover {{ color: {C['bright']}; }}
QMessageBox {{ background: {C['bg']}; }}
QMessageBox QLabel {{ color: {C['text']}; }}
"""

# Ícones de traço simples (24x24). "{c}" é substituído pela cor.
_SVG = {
    "folder": '<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.2h8.5A1.5 1.5 0 0 1 21 8.7v9.8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/>',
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
    "more": '<circle cx="5.5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18.5" cy="12" r="1.2"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M13.5 6.5l4 4"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "chev_up": '<path d="M6 15l6-6 6 6"/>',
    "chev_down": '<path d="M6 9l6 6 6-6"/>',
    "pc": '<rect x="3" y="4.5" width="18" height="12" rx="1.5"/><path d="M8.5 20h7M12 16.5V20"/>',
    "drive": '<path d="M8.6 3.5h6.8l6 10.4-3.4 5.9H6l-3.4-5.9z"/><path d="M8.6 3.5l6 10.4H2.6M15.4 3.5L9 14.5M21.4 13.9L18 19.8"/>',
}


def rgba(hexcol: str, alpha: float) -> str:
    h = hexcol.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha:.2f})"


def icon(name: str, color: str | None = None, size: int = 20) -> QIcon:
    return QIcon(pixmap(name, color, size))


def pixmap(name: str, color: str | None = None, size: int = 20, stroke: float = 1.8) -> QPixmap:
    col = color or C["text"]
    body = _SVG.get(name, _SVG["info"])
    fill = col if name in ("play", "more") else "none"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{fill}" '
           f'stroke="{col}" stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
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


APP_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
<defs>
 <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
  <stop offset="0" stop-color="#1f3a55"/><stop offset="1" stop-color="#0f1923"/></linearGradient>
 <linearGradient id="ac" x1="0" y1="0" x2="1" y2="0">
  <stop offset="0" stop-color="#06bfff"/><stop offset="1" stop-color="#2d73ff"/></linearGradient>
</defs>
<rect x="12" y="12" width="232" height="232" rx="48" fill="url(#bg)"/>
<path d="M76 172h108a34 34 0 0 0 5-67.6A47.5 47.5 0 0 0 98 92a37.8 37.8 0 0 0-22 80z"
      fill="none" stroke="#c7d5e0" stroke-width="12" stroke-linejoin="round"/>
<g fill="none" stroke="url(#ac)" stroke-width="11" stroke-linecap="round" stroke-linejoin="round">
 <path d="M160 128a32 32 0 0 0-57.5-14"/><path d="M98 99v16h16"/>
 <path d="M96 140a32 32 0 0 0 57.5 14"/><path d="M158 169v-16h-16"/>
</g>
</svg>"""


def app_icon() -> QIcon:
    ic = QIcon()
    r = QSvgRenderer(QByteArray(APP_ICON_SVG.encode()))
    for s in (16, 22, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        r.render(p)
        p.end()
        ic.addPixmap(pm)
    return ic


def apply_theme(app, data_dir) -> None:
    """Aplica o QSS gerando as imagens auxiliares (check e setas) na pasta de dados."""
    from pathlib import Path
    qss = QSS
    for name, col, size, stroke in (("check", "#ffffff", 14, 2.6), ("chev_up", "#c7d5e0", 12, 2.6),
                                    ("chev_down", "#c7d5e0", 12, 2.6)):
        f = Path(data_dir) / f"{name}.png"
        try:
            pixmap(name, col, size, stroke).save(str(f))
        except Exception:
            pass
        qss = qss.replace(f":/{name}", str(f))
    app.setStyleSheet(qss)
