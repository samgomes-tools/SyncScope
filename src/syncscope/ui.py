"""Janela principal do SyncScope."""
from __future__ import annotations

import json
import os
import platform
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSize, QProcess, QProcessEnvironment, QEvent
from PySide6.QtGui import QAction, QGuiApplication, QPainter, QPixmap, QColor, QIcon
from PySide6.QtWidgets import (QMainWindow, QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel,
                               QPushButton, QStackedWidget, QScrollArea, QProgressBar, QToolButton,
                               QMenu, QTableWidget, QTableWidgetItem, QHeaderView, QComboBox,
                               QCheckBox, QSpinBox, QLineEdit, QGridLayout, QMessageBox,
                               QSystemTrayIcon, QApplication, QSizePolicy, QAbstractItemView)

from .config import (Config, SyncPair, Account, MODES, APP_NAME, APP_VERSION, LOG_FILE,
                     RCLONE_CONF)
from .engine import (detect_rclone, RcloneCall, human_bytes, read_rclone_conf, remove_remote,
                     fetch_google_identity, JobStats)
from .manager import SyncManager
from .dialogs import ConnectDialog, PairDialog
from .theme import C, icon, pixmap, app_icon, rgba, mix, tray_pixmap
from .widgets import (Toggle, SpinIcon, Avatar, StatTile, SettingRow, hline, Card, NavList, AnimatedStack,
                      InlineMessage, SmoothProgress, FormLayout)
from . import system
from .updater import (UpdateChecker, UpdateDownloader, UpdateInfo, AutoCheck, can_self_update,
                      running_appimage, PROJECT_PAGE, is_newer)

MODE_ICON = {"bi": "bi", "up": "up", "down": "down", "mirror_up": "up", "mirror_down": "down"}


def _disconnect(sig) -> None:
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            sig.disconnect()
        except (RuntimeError, TypeError):
            pass


def ago(ts: float) -> str:
    if not ts:
        return "nunca"
    d = time.time() - ts
    if d < 45:
        return "agora mesmo"
    if d < 3600:
        return f"há {int(d // 60) or 1} min"
    if d < 86400:
        return f"há {int(d // 3600)} h"
    return time.strftime("em %d/%m às %H:%M", time.localtime(ts))


def lbl(text="", name=None, wrap=False) -> QLabel:
    l = QLabel(text)
    if name:
        l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


def icon_label(name: str, color: str, size: int = 18) -> QLabel:
    l = QLabel()
    l.setPixmap(pixmap(name, color, size))
    l.setFixedSize(size + 2, size + 2)
    return l


# ================================================================ cards
class _ModeColor(dict):
    """Cores dos modos, lidas da paleta ativa (claro/escuro)."""
    _KEYS = {"bi": "accent", "up": "ok", "down": "purple", "mirror_up": "warn", "mirror_down": "warn"}

    def __getitem__(self, k):
        return C[self._KEYS[k]]


MODE_COLOR = _ModeColor()


def menu_icon(name: str) -> "QIcon":
    """Ícone de menu claro que fica escuro quando o item está destacado."""
    from PySide6.QtGui import QIcon
    ic = QIcon()
    ic.addPixmap(pixmap(name, C["menu_text"], 16), QIcon.Normal)
    ic.addPixmap(pixmap(name, C["menu_text"], 16), QIcon.Active)
    return ic


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


class PairCard(Card):
    def __init__(self, win: "MainWindow", pair: SyncPair) -> None:
        super().__init__()
        self.win, self.pid = win, pair.id
        self._state = "idle"
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.ArrowCursor)
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 14, 10, 14)
        root.setSpacing(14)
        self.ico = QLabel()
        self.ico.setFixedSize(44, 44)
        self.ico.setAlignment(Qt.AlignCenter)
        root.addWidget(self.ico, 0, Qt.AlignTop)

        mid = QVBoxLayout()
        mid.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(10)
        self.title = lbl("", "h2")
        self.chip = QLabel()
        top.addWidget(self.title)
        top.addWidget(self.chip, 0, Qt.AlignVCenter)
        top.addStretch(1)
        self.when = lbl("", "muted")
        self.when.setObjectName("small")
        top.addWidget(self.when)
        mid.addLayout(top)

        def path_row(ic_name):
            h = QHBoxLayout()
            h.setSpacing(7)
            i = QLabel()
            i.setPixmap(pixmap(ic_name, C["muted"], 14))
            i.setFixedSize(16, 16)
            t = lbl("", "muted")
            t.setTextInteractionFlags(Qt.TextSelectableByMouse)
            h.addWidget(i)
            h.addWidget(t, 1)
            return h, t
        r1, self.local_lbl = path_row("folder")
        self.local_ico = r1.itemAt(0).widget()
        r2, self.remote_lbl = path_row("drive")
        mid.addLayout(r1)
        mid.addLayout(r2)

        st = QHBoxLayout()
        st.setSpacing(7)
        st.setContentsMargins(0, 4, 0, 0)
        self.st_ico = SpinIcon(15)
        self.status = lbl("")
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.fix_btn = QPushButton("Corrigir")
        self.fix_btn.setObjectName("link")
        self.fix_btn.setCursor(Qt.PointingHandCursor)
        self.fix_btn.clicked.connect(self._fix)
        st.addWidget(self.st_ico)
        st.addWidget(self.status, 1)
        st.addWidget(self.fix_btn)
        mid.addLayout(st)
        self.bar = SmoothProgress()
        self.bar.setFixedHeight(6)
        self.bar.setVisible(False)
        mid.addWidget(self.bar)
        self.current = lbl("", "small")
        self.current.setVisible(False)
        mid.addWidget(self.current)
        root.addLayout(mid, 1)

        btns = QVBoxLayout()
        btns.setSpacing(2)
        self.sync_btn = QToolButton()
        self.sync_btn.setIconSize(QSize(18, 18))
        self.sync_btn.setFixedSize(32, 32)
        self.sync_btn.setCursor(Qt.PointingHandCursor)
        self.sync_btn.clicked.connect(self._sync_click)
        self.more = QToolButton()
        self.more.setIcon(icon("more"))
        self.more.setIconSize(QSize(18, 18))
        self.more.setFixedSize(32, 32)
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.setToolTip("Mais opções")
        self.more.clicked.connect(self._menu)
        btns.addWidget(self.sync_btn)
        btns.addWidget(self.more)
        btns.addStretch(1)
        root.addLayout(btns)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: self._menu(self.mapToGlobal(pos)))
        self.refresh()

    @property
    def pair(self) -> SyncPair:
        return self.win.cfg.pair(self.pid)

    def mouseDoubleClickEvent(self, e) -> None:
        system.open_path(self.pair.local_path)

    def _set_state(self, state: str) -> None:
        self._state = state

    def refresh(self) -> None:
        p = self.pair
        if not p:
            return
        m = self.win.mgr
        acc = self.win.cfg.account(p.account_id)
        self.title.setText(p.name)
        mc = MODE_COLOR[p.mode]
        self.chip.setText(MODES[p.mode])
        self.chip.setStyleSheet(f"background:{rgba(mc, 0.16)}; color:{C['text']}; border:1px solid {rgba(mc, 0.55)};"
                                "border-radius:4px; padding:0px 7px; font-size:8.5pt;")
        home = str(Path.home())
        lp = p.local_path.replace(home, "~", 1) if p.local_path.startswith(home) else p.local_path
        self.local_lbl.setText(lp)
        remote = "/" + p.remote_path if p.remote_path else "/ (raiz)"
        self.remote_lbl.setText(f"{acc.label if acc else '?'}  ·  Google Drive{remote}")
        self.local_ico.setPixmap(pixmap("disk" if p.source == "disk" else "folder", C["muted"], 14))
        running, queued = m.is_running(p.id), m.is_queued(p.id)
        if running:
            state, ic, col = "sync", "sync", C["accent"]
        elif not p.enabled:
            state, ic, col = "idle", "pause", C["muted"]
        elif p.last_result == "erro":
            state, ic, col = "err", "alert", C["err"]
        elif p.last_result == "conflito":
            state, ic, col = "warn", "alert", C["warn"]
        elif p.last_sync:
            state, ic, col = "ok", "check", C["ok"]
        else:
            state, ic, col = "idle", "clock", C["muted"]
        self._set_state(state)
        tile = col if state != "idle" else C["accent"]
        self.ico.setStyleSheet(f"background:{rgba(tile, 0.14)}; border-radius:6px;")
        kind = "folder"
        if p.source == "disk":
            kind = "usb" if p.local_path.startswith(("/media/", "/run/media/")) else "disk"
        self.ico.setPixmap(pixmap(kind, tile, 24))
        self.st_ico.set_icon(ic, col, spinning=running)
        busy = running or queued
        self.sync_btn.setIcon(icon("pause" if busy else "sync", C["text"]))
        self.sync_btn.setToolTip("Parar" if busy else "Sincronizar agora")
        self.when.setText(f"Última: {ago(p.last_sync)}" if p.last_sync and not running else "")
        self.bar.setVisible(running)
        self.current.setVisible(running)
        self.fix_btn.setVisible(state == "err" and not running)
        if running:
            self.update_progress(m.stats(p.id))
        elif queued:
            self._status("Na fila…", C["muted"])
        elif not p.enabled:
            self._status("Pausada", C["muted"])
        elif p.last_result == "erro":
            self._status(p.last_message, C["err"])
        elif p.last_result == "pausado":
            self._status("Interrompida — continua na próxima sincronização", C["muted"])
        elif p.last_sync:
            extra = f" · {p.last_message}" if p.last_result == "conflito" else ""
            nxt = "Sincronização manual" if not p.interval_min else (
                "Monitorando alterações" if p.watch and p.mode not in ("down", "mirror_down")
                else f"Verificando a cada {p.interval_min} min")
            self._status(("Tudo em dia" + extra) + f"  ·  {nxt}", C["text"])
        else:
            self._status("Aguardando a primeira sincronização", C["muted"])

    def _status(self, text, color) -> None:
        self.status.setText(text)
        self.status.setToolTip(text if len(text) > 60 else "")
        self.status.setStyleSheet(f"color:{color}")

    def _fix(self) -> None:
        p = self.pair
        if p.mode == "bi":
            self.win.resync(p)
        else:
            self.win.mgr.enqueue(p.id, manual=True)

    def update_progress(self, s: JobStats | None) -> None:
        if not s or (s.total_transfers == 0 and s.total_bytes == 0):
            self.bar.setRange(0, 0)
            self._status("Comparando arquivos…", C["text"])
            self.current.setText("")
            return
        if self.bar.maximum() != 100:
            self.bar.setRange(0, 100)
        self.bar.set_smooth(s.percent)
        parts = [f"{s.percent}%", f"{s.transfers} de {plural(s.total_transfers, 'arquivo', 'arquivos')}"]
        if s.total_bytes:
            parts.append(f"{human_bytes(s.bytes)} de {human_bytes(s.total_bytes)}")
        if s.speed > 1:
            parts.append(f"{human_bytes(s.speed)}/s")
        if s.eta:
            e = int(s.eta)
            parts.append(f"faltam {e // 60} min" if e >= 60 else f"faltam {e} s")
        self._status("Sincronizando  ·  " + "  ·  ".join(parts), C["text"])
        if s.current:
            name, pct = s.current[0]
            more = f"   +{len(s.current) - 1} em andamento" if len(s.current) > 1 else ""
            self.current.setText(f"{name[-80:]}  —  {pct}%{more}")
        else:
            self.current.setText("")

    def _sync_click(self) -> None:
        m = self.win.mgr
        if m.is_running(self.pid) or m.is_queued(self.pid):
            m.cancel(self.pid)
        else:
            m.enqueue(self.pid, manual=True)

    def _menu(self, pos=None) -> None:
        p = self.pair
        menu = QMenu(self)
        menu.addAction(menu_icon("sync"), "Sincronizar agora",
                       lambda: self.win.mgr.enqueue(p.id, manual=True))
        menu.addAction(menu_icon("folder"), "Abrir pasta no computador",
                       lambda: system.open_path(p.local_path))
        menu.addAction(menu_icon("external"), "Abrir no Google Drive",
                       lambda: self.win.open_in_drive(p))
        menu.addSeparator()
        menu.addAction(menu_icon("pause" if p.enabled else "play"),
                       "Pausar esta pasta" if p.enabled else "Retomar esta pasta",
                       lambda: self.win.toggle_pair(p))
        menu.addAction(menu_icon("edit"), "Editar…", lambda: self.win.edit_pair(p))
        menu.addAction(menu_icon("activity"), "Ver atividade",
                       lambda: self.win.show_activity(p.id))
        if p.mode == "bi":
            menu.addAction(menu_icon("bi"), "Ressincronizar (refazer comparação)",
                           lambda: self.win.resync(p))
        menu.addSeparator()
        menu.addAction(menu_icon("trash"), "Parar de sincronizar…",
                       lambda: self.win.remove_pair(p))
        menu.exec(pos if pos is not None else self.more.mapToGlobal(self.more.rect().bottomLeft()))


# ============================================================ janela
class MainWindow(QMainWindow):
    NAV = (("pastas", "Pastas", "folder"), ("atividade", "Atividade", "activity"),
           ("contas", "Contas", "user"), ("diag", "Diagnóstico", "diag"),
           ("config", "Configurações", "gear"), ("sobre", "Sobre", "info"))

    def __init__(self, cfg: Config) -> None:
        super().__init__()
        self.cfg = cfg
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1080, 700)
        self.setMinimumSize(880, 560)
        self.rc, self.rc_all = detect_rclone(cfg.settings.rclone_choice)
        self.mgr = SyncManager(cfg, self.rc)
        self.cards: dict[str, PairCard] = {}
        self.quota: dict[str, dict] = {}
        self._act_buffer: list[tuple] = []
        self._calls = []

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self._sidebar())
        self.stack = AnimatedStack()
        h.addWidget(self.stack, 1)

        self.pages = {}
        for key, builder in (("pastas", self._page_pairs), ("atividade", self._page_activity),
                             ("contas", self._page_accounts), ("diag", self._page_diag),
                             ("config", self._page_settings), ("sobre", self._page_about)):
            w = builder()
            self.pages[key] = w
            self.stack.addWidget(w)
        self.nav_to("pastas")

        self.mgr.pair_state.connect(self._pair_state)
        self.mgr.pair_progress.connect(self._pair_progress)
        self.mgr.activity.connect(self._activity)
        self.mgr.log.connect(self._log)
        self.mgr.overall.connect(self._update_header)
        self.mgr.notify.connect(self._notify)
        self.mgr.watcher.limit_reached.connect(lambda m: self._notify("Limite de monitoramento", m, True))

        self._flush = QTimer(self)
        self._flush.setInterval(400)
        self._flush.timeout.connect(self._flush_activity)
        self._flush.start()
        self._clock = QTimer(self)
        self._clock.setInterval(30_000)
        self._clock.timeout.connect(self._refresh_cards)
        self._clock.start()

        self._setup_tray()
        self._setup_updates()
        self._load_activity()
        self.rebuild_cards()
        self.refresh_accounts()
        self._update_header()
        if not cfg.settings.paused:
            QTimer.singleShot(2500, lambda: self.mgr.sync_all(manual=False))

    # ------------------------------------------------------- estrutura
    def _sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(230)
        v = QVBoxLayout(side)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        # faixa do topo, da mesma altura do cabeçalho das páginas (como no Plasma 6)
        top = QFrame()
        top.setObjectName("header")
        top.setFixedHeight(48)
        brand = QHBoxLayout(top)
        brand.setContentsMargins(14, 0, 8, 0)
        brand.setSpacing(9)
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(22, 22))
        brand.addWidget(logo)
        brand.addWidget(lbl("SyncScope", "brand"))
        brand.addStretch(1)
        self.hide_btn = QToolButton()
        self.hide_btn.setIcon(icon("minimize", C["text"], 18))
        self.hide_btn.setIconSize(QSize(18, 18))
        self.hide_btn.setToolTip("Minimizar para a bandeja do sistema")
        self.hide_btn.clicked.connect(self.hide_to_tray)
        brand.addWidget(self.hide_btn)
        v.addWidget(top)

        body = QVBoxLayout()
        body.setContentsMargins(8, 8, 8, 8)
        body.setSpacing(0)
        self.nav = NavList()
        for key, text, ic in self.NAV:
            self.nav.add(key, text, ic)
        self.nav.changed.connect(self.nav_to)
        body.addWidget(self.nav)
        body.addStretch(1)
        v.addLayout(body, 1)

        # rodapé: estado geral + conta
        foot = QFrame()
        foot.setObjectName("footer")
        fl = QVBoxLayout(foot)
        fl.setContentsMargins(12, 10, 12, 12)
        fl.setSpacing(8)
        st = QHBoxLayout()
        st.setSpacing(8)
        self.side_status_ico = SpinIcon(16)
        self.side_status = lbl("", "small")
        st.addWidget(self.side_status_ico)
        st.addWidget(self.side_status, 1)
        fl.addLayout(st)
        fl.addWidget(hline())
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 2, 0, 0)
        bl.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(9)
        self.side_avatar = Avatar(32)
        row.addWidget(self.side_avatar)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.side_name = lbl("")
        self.side_name.setStyleSheet("font-weight:600;")
        self.side_acc = lbl("", "small")
        col.addWidget(self.side_name)
        col.addWidget(self.side_acc)
        row.addLayout(col, 1)
        bl.addLayout(row)
        self.side_quota = SmoothProgress()
        self.side_quota.setFixedHeight(5)
        self.side_quota_txt = lbl("", "small")
        bl.addWidget(self.side_quota)
        bl.addWidget(self.side_quota_txt)
        box.mousePressEvent = lambda e: (self.nav.select("contas"), self.nav_to("contas"))
        box.setCursor(Qt.PointingHandCursor)
        box.setToolTip("Ver contas")
        fl.addWidget(box)
        v.addWidget(foot)
        return side

    def nav_to(self, key: str) -> None:
        keys = [k for k, _, _ in self.NAV]
        cur = self.stack.currentWidget()
        old = next((k for k, w in self.pages.items() if w is cur), key)
        if self.nav.current() != key:
            self.nav.select(key)
        direction = 1 if keys.index(key) >= keys.index(old) else -1
        if key == "diag":
            self.refresh_diag()
        self.stack.slide_to(self.pages[key], direction)

    def _page(self, title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout, QHBoxLayout]:
        """Página no estilo Kirigami: barra de título própria (título + ações) e conteúdo."""
        w = QWidget()
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        hd = QFrame()
        hd.setObjectName("header")
        hd.setFixedHeight(48)
        top = QHBoxLayout(hd)
        top.setContentsMargins(18, 0, 10, 0)
        top.setSpacing(6)
        t = lbl(title, "h1")
        top.addWidget(t)
        top.addStretch(1)
        outer.addWidget(hd)
        body = QWidget()
        body.setObjectName("content")
        v = QVBoxLayout(body)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(12)
        if subtitle:
            v.addWidget(lbl(subtitle, "muted"))
        outer.addWidget(body, 1)
        return w, v, top

    @staticmethod
    def _tool(text: str, ic: str, cb, primary: bool = False) -> QPushButton:
        b = QPushButton(("  " + text) if text else "")
        b.setObjectName("primary" if primary else "flat")
        b.setIcon(icon(ic, C["text"], 18))
        b.setIconSize(QSize(18, 18))
        b.clicked.connect(cb)
        return b

    # ---------------------------------------------------------- pastas
    def _page_pairs(self) -> QWidget:
        w, v, top = self._page("Pastas sincronizadas")
        self.pause_btn = self._tool("Pausar", "pause", lambda: self.mgr.pause_all(not self.cfg.settings.paused))
        self.sync_all_btn = self._tool("Sincronizar tudo", "sync", lambda: self.mgr.sync_all(manual=True))
        add = self._tool("Adicionar…", "plus", self.add_pair, primary=True)
        top.addWidget(self.pause_btn)
        top.addWidget(self.sync_all_btn)
        top.addSpacing(4)
        top.addWidget(add)

        # resumo do estado geral
        hero = Card(hoverable=False)
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(16, 12, 16, 12)
        hl.setSpacing(12)
        self.hd_ico = SpinIcon(28)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.hd_text = lbl("", "h2")
        self.hd_sub = lbl("", "muted")
        col.addWidget(self.hd_text)
        col.addWidget(self.hd_sub)
        hl.addWidget(self.hd_ico)
        hl.addLayout(col, 1)
        v.addWidget(hero)

        self.tiles_w = QWidget()
        tiles = QHBoxLayout(self.tiles_w)
        tiles.setContentsMargins(0, 0, 0, 0)
        tiles.setSpacing(10)
        self.t_pairs = StatTile("folder", C["accent"], "pastas")
        self.t_ok = StatTile("check", C["ok"], "em dia")
        self.t_err = StatTile("alert", C["muted"], "com erro")
        self.t_space = StatTile("cloud", C["purple"], "no Google Drive")
        for t in (self.t_pairs, self.t_ok, self.t_err, self.t_space):
            tiles.addWidget(t)
        v.addWidget(self.tiles_w)
        self.update_banner = InlineMessage()
        v.addWidget(self.update_banner)
        self.banner = InlineMessage()
        self.banner_btn = self.banner.btn
        v.addWidget(self.banner)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("scrollinner")
        inner.setStyleSheet("#scrollinner{background:transparent}")
        self.cards_lay = QVBoxLayout(inner)
        self.cards_lay.setContentsMargins(0, 2, 6, 2)
        self.cards_lay.setSpacing(8)
        self.cards_lay.addStretch(1)
        sc.setWidget(inner)
        v.addWidget(sc, 1)
        self.empty = QFrame()
        el = QVBoxLayout(self.empty)
        el.setContentsMargins(0, 40, 0, 0)
        el.setAlignment(Qt.AlignCenter)
        el.setSpacing(6)
        big = QLabel()
        big.setPixmap(pixmap("cloud", mix(C["content"], C["text"], 0.35), 96, 1.1))
        big.setAlignment(Qt.AlignCenter)
        self.empty_title = lbl("", "h1")
        self.empty_title.setAlignment(Qt.AlignCenter)
        self.empty_sub = lbl("", "muted", True)
        self.empty_sub.setAlignment(Qt.AlignCenter)
        self.empty_btn = QPushButton()
        self.empty_btn.setObjectName("primary")
        el.addWidget(big)
        el.addWidget(self.empty_title)
        el.addWidget(self.empty_sub)
        el.addSpacing(10)
        el.addWidget(self.empty_btn, 0, Qt.AlignCenter)
        self.cards_lay.insertWidget(0, self.empty)
        return w

    def rebuild_cards(self) -> None:
        for c in self.cards.values():
            c.setParent(None)
            c.deleteLater()
        self.cards.clear()
        for i, p in enumerate(self.cfg.pairs):
            card = PairCard(self, p)
            self.cards[p.id] = card
            self.cards_lay.insertWidget(i + 1, card)
        has_acc = bool(self.cfg.accounts)
        self.empty.setVisible(not self.cfg.pairs)
        self.tiles_w.setVisible(bool(self.cfg.pairs))
        _disconnect(self.empty_btn.clicked)
        if not has_acc:
            self.empty_title.setText("Conecte sua conta do Google")
            self.empty_sub.setText("Depois escolha quais pastas do computador ficam sincronizadas com o Drive.")
            self.empty_btn.setText("  Conectar conta do Google")
            self.empty_btn.setIcon(icon("user", C["text"]))
            self.empty_btn.clicked.connect(self.connect_account)
        else:
            self.empty_title.setText("Nenhuma pasta sincronizada ainda")
            self.empty_sub.setText("Escolha uma pasta ou um disco inteiro do computador e uma pasta do Drive\n"
                                   "para manter os dois sempre iguais.")
            self.empty_btn.setText("  Adicionar pasta ou disco")
            self.empty_btn.setIcon(icon("plus", C["text"]))
            self.empty_btn.clicked.connect(self.add_pair)
        self._update_banner()
        self.mgr.refresh_watches()
        if hasattr(self, "act_pair"):
            self._refresh_pair_filter()

    def _update_banner(self) -> None:
        _disconnect(self.banner_btn.clicked)
        if not self.rc:
            self.banner.set_message("error", "O motor de sincronização (rclone) não foi encontrado.",
                                    "Abrir Diagnóstico")
            self.banner_btn.clicked.connect(lambda: self.nav_to("diag"))
            self.banner.animate_show()
        elif not self.mgr.watcher.available:
            self.banner.set_message("warning", "Não foi possível monitorar alterações locais; as pastas serão "
                                    "verificadas pelo intervalo.", "Diagnóstico")
            self.banner_btn.clicked.connect(lambda: self.nav_to("diag"))
            self.banner.animate_show()
        else:
            self.banner.animate_hide()

    def _update_tiles(self) -> None:
        if not hasattr(self, "t_pairs"):
            return
        ps = self.cfg.pairs
        n_ok = sum(1 for p in ps if p.last_result in ("ok", "conflito") and p.enabled)
        n_err = sum(1 for p in ps if p.last_result == "erro" and p.enabled)
        n_run = len(self.mgr.running)
        self.t_pairs.set(str(len(ps)), "pasta" if len(ps) == 1 else "pastas")
        self.t_ok.set(str(n_run) if n_run else str(n_ok), "sincronizando" if n_run else "em dia",
                      C["accent"] if n_run else C["ok"], "sync" if n_run else "check")
        self.t_err.set(str(n_err), "com erro", C["err"] if n_err else C["muted"])
        tot = used = 0
        for a in self.cfg.accounts:
            q = self.quota.get(a.id) or {}
            tot += q.get("total", 0) or 0
            used += q.get("used", 0) or 0
        if tot:
            self.t_space.set(f"{used * 100 / tot:.0f}%", f"de {human_bytes(tot)} usados")
        else:
            self.t_space.set("—", "espaço no Drive")

    def _refresh_cards(self) -> None:
        for c in self.cards.values():
            c.refresh()
        self._update_header()

    def _pair_state(self, pid: str) -> None:
        if pid in self.cards:
            self.cards[pid].refresh()
        self._update_header()

    def _pair_progress(self, pid: str, st) -> None:
        if pid in self.cards:
            self.cards[pid].update_progress(st)
        self._update_header()

    def add_pair(self) -> None:
        if not self.cfg.accounts:
            self.connect_account()
            if not self.cfg.accounts:
                return
        dlg = PairDialog(self.cfg, self.rc, parent=self)
        if dlg.exec():
            self.cfg.pairs.append(dlg.pair)
            self.cfg.save()
            self.rebuild_cards()
            self.mgr.enqueue(dlg.pair.id, manual=True)

    def edit_pair(self, p: SyncPair) -> None:
        if self.mgr.is_running(p.id):
            self.mgr.cancel(p.id)
        dlg = PairDialog(self.cfg, self.rc, p, parent=self)
        if dlg.exec():
            self.cfg.save()
            self.rebuild_cards()
            self.mgr.enqueue(p.id, manual=True)

    def toggle_pair(self, p: SyncPair) -> None:
        p.enabled = not p.enabled
        if not p.enabled:
            self.mgr.cancel(p.id)
        self.cfg.save()
        self.mgr.refresh_watches()
        self.cards[p.id].refresh()
        if p.enabled:
            self.mgr.enqueue(p.id, manual=True)

    def resync(self, p: SyncPair) -> None:
        if QMessageBox.question(
                self, "Ressincronizar",
                "Isso refaz a comparação entre as duas pastas: arquivos que estão só de um lado "
                "são copiados para o outro (nada é apagado). Use se a sincronização parou com erro. Continuar?") \
                == QMessageBox.Yes:
            self.mgr.enqueue(p.id, force_resync=True, manual=True)

    def remove_pair(self, p: SyncPair) -> None:
        r = QMessageBox.question(self, "Parar de sincronizar",
                                 f"Parar de sincronizar “{p.name}”?\n\nNenhum arquivo será apagado: "
                                 "a pasta continua no computador e no Google Drive.")
        if r == QMessageBox.Yes:
            self.mgr.remove_pair(p.id)
            self.rebuild_cards()

    def open_in_drive(self, p: SyncPair) -> None:
        if p.remote_id:
            system.open_path(f"https://drive.google.com/drive/folders/{p.remote_id}")
            return
        acc = self.cfg.account(p.account_id)
        if not self.rc or not acc or not p.remote_path:
            system.open_path("https://drive.google.com/drive/my-drive")
            return
        parent, name = os.path.split(p.remote_path)
        call = RcloneCall(self.rc, ["lsjson", f"{acc.remote}:{parent}", "--dirs-only"], self)

        def done(code, out, err):
            try:
                for e in json.loads(out):
                    if e.get("Name") == name and e.get("ID"):
                        p.remote_id = e["ID"]
                        self.cfg.save()
                        system.open_path(f"https://drive.google.com/drive/folders/{p.remote_id}")
                        return
            except ValueError:
                pass
            system.open_path("https://drive.google.com/drive/my-drive")
        call.done.connect(done)
        self._calls.append(call.start())

    # -------------------------------------------------------- cabeçalho
    def _update_header(self) -> None:
        m = self.mgr
        n_run, n_q = len(m.running), len(m.queue)
        paused = self.cfg.settings.paused
        errs = [p for p in self.cfg.pairs if p.last_result == "erro" and p.enabled]
        if paused:
            ic, col, t, s = "pause", C["muted"], "Sincronização pausada", "Clique em Retomar para continuar."
        elif not self.rc:
            ic, col, t, s = "alert", C["err"], "Motor de sincronização ausente", "Veja a aba Diagnóstico."
        elif n_run:
            sp = m.total_speed()
            ic, col = "sync", C["accent"]
            t = "Sincronizando " + plural(n_run, "pasta", "pastas") + (f"  ·  {n_q} na fila" if n_q else "")
            s = f"{human_bytes(sp)}/s" if sp > 1 else "Comparando arquivos…"
        elif errs:
            ic, col, t = "alert", C["err"], plural(len(errs), "pasta com erro", "pastas com erro")
            s = "Clique em Corrigir no cartão da pasta ou abra o menu ⋮ para mais opções."
        elif not self.cfg.pairs:
            ic, col, t, s = "cloud", C["muted"], "Nenhuma pasta configurada", "Adicione uma pasta para começar."
        else:
            last = max((p.last_sync for p in self.cfg.pairs), default=0)
            ic, col, t, s = "check", C["ok"], "Tudo sincronizado", f"Última sincronização {ago(last)}"
        self.hd_text.setText(t)
        self.hd_sub.setText(s)
        self.pause_btn.setText("  Retomar" if paused else "  Pausar")
        self.pause_btn.setIcon(icon("play" if paused else "pause", C["text"]))
        self.sync_all_btn.setEnabled(bool(self.cfg.pairs) and bool(self.rc))
        self._update_tray(ic, t)
        self._update_tiles()
        self.hd_ico.set_icon(ic, col, spinning=(ic == "sync"))
        self.side_status_ico.set_icon(ic, col, spinning=(ic == "sync"))
        self.side_status.setText(t)
        self.nav.set_badge("pastas", str(len(errs)) if errs else "", C["err"])

    # -------------------------------------------------------- atividade
    def _page_activity(self) -> QWidget:
        w, v, top = self._page("Atividade", "Arquivos enviados, baixados e removidos recentemente.")
        self.act_filter = QComboBox()
        for k, t in (("", "Tudo"), ("up", "Enviados"), ("down", "Baixados"), ("removido", "Removidos"),
                     ("conflito", "Conflitos"), ("erro", "Erros e avisos")):
            self.act_filter.addItem(t, k)
        self.act_filter.currentIndexChanged.connect(self._apply_filter)
        self.act_pair = QComboBox()
        self.act_pair.currentIndexChanged.connect(self._apply_filter)
        clear = QPushButton("Limpar")
        clear.clicked.connect(self._clear_activity)
        clear.setObjectName("flat")
        clear.setIcon(icon("trash", C["text"], 18))
        clear.setText("  Limpar")
        top.addWidget(self.act_pair)
        top.addWidget(self.act_filter)
        top.addWidget(clear)
        self.act = QTableWidget(0, 4)
        self.act.setHorizontalHeaderLabels(["Quando", "Pasta", "Ação", "Arquivo / mensagem"])
        self.act.verticalHeader().hide()
        self.act.setShowGrid(False)
        self.act.setAlternatingRowColors(True)
        self.act.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.act.setSelectionBehavior(QAbstractItemView.SelectRows)
        hh = self.act.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        self.act.verticalHeader().setDefaultSectionSize(30)
        self.act.cellDoubleClicked.connect(self._open_activity_row)
        v.addWidget(self.act, 1)
        return w

    def _activity(self, pid, kind, name, direction) -> None:
        self._act_buffer.append((time.time(), pid, kind, name, direction))

    def _log(self, pid, lvl, text) -> None:
        if lvl in ("error", "critical", "warning"):
            self._act_buffer.append((time.time(), pid, "erro" if lvl != "warning" else "aviso", text, ""))
        elif lvl == "notice" and ("successful" in text.lower() or "resync" in text.lower()):
            self._act_buffer.append((time.time(), pid, "info", text, ""))

    def _flush_activity(self) -> None:
        if not self._act_buffer:
            return
        batch, self._act_buffer = self._act_buffer, []
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as fh:
                for e in batch:
                    fh.write(json.dumps(e, ensure_ascii=False) + "\n")
        except OSError:
            pass
        self.act.setUpdatesEnabled(False)
        for e in batch:
            self._add_row(*e)
        while self.act.rowCount() > 3000:
            self.act.removeRow(self.act.rowCount() - 1)
        self.act.setUpdatesEnabled(True)

    def _add_row(self, ts, pid, kind, name, direction) -> None:
        p = self.cfg.pair(pid)
        label, ic, col = {
            "novo": ("Enviado" if direction == "up" else "Baixado", "up" if direction == "up" else "down", C["accent"]),
            "atualizado": ("Atualizado ↑" if direction == "up" else "Atualizado ↓",
                           "up" if direction == "up" else "down", C["accent"]),
            "movido": ("Movido", "external", C["accent"]),
            "removido": ("Removido no Drive" if direction == "up" else "Removido no PC", "trash", C["muted"]),
            "conflito": ("Conflito", "alert", C["warn"]),
            "erro": ("Erro", "alert", C["err"]),
            "aviso": ("Aviso", "alert", C["warn"]),
            "info": ("Info", "info", C["muted"]),
        }.get(kind, (kind, "info", C["muted"]))
        self.act.insertRow(0)
        t = QTableWidgetItem(time.strftime("%d/%m %H:%M:%S", time.localtime(ts)))
        t.setForeground(QColor(C["muted"]))
        pi = QTableWidgetItem(p.name if p else "—")
        pi.setData(Qt.UserRole, pid)
        a = QTableWidgetItem(icon(ic, col, 16), label)
        a.setData(Qt.UserRole, direction if kind in ("novo", "atualizado") else kind)
        a.setForeground(QColor(col if kind in ("erro", "aviso", "conflito") else C["text"]))
        f = QTableWidgetItem(name)
        f.setToolTip(name)
        for c, it in enumerate((t, pi, a, f)):
            self.act.setItem(0, c, it)
        self._filter_row(0)

    def _filter_row(self, r: int) -> None:
        want = self.act_filter.currentData()
        wp = self.act_pair.currentData()
        kind = self.act.item(r, 2).data(Qt.UserRole)
        pid = self.act.item(r, 1).data(Qt.UserRole)
        ok = (not want or kind == want or (want == "erro" and kind in ("erro", "aviso"))) and (not wp or pid == wp)
        self.act.setRowHidden(r, not ok)

    def _apply_filter(self, *_):
        for r in range(self.act.rowCount()):
            self._filter_row(r)

    def _refresh_pair_filter(self) -> None:
        cur = self.act_pair.currentData()
        self.act_pair.blockSignals(True)
        self.act_pair.clear()
        self.act_pair.addItem("Todas as pastas", "")
        for p in self.cfg.pairs:
            self.act_pair.addItem(p.name, p.id)
        self.act_pair.setCurrentIndex(max(0, self.act_pair.findData(cur)))
        self.act_pair.blockSignals(False)

    def show_activity(self, pid: str) -> None:
        self._refresh_pair_filter()
        self.act_pair.setCurrentIndex(max(0, self.act_pair.findData(pid)))
        self.nav_to("atividade")

    def _open_activity_row(self, r, _c) -> None:
        p = self.cfg.pair(self.act.item(r, 1).data(Qt.UserRole))
        name = self.act.item(r, 3).text()
        if p:
            target = Path(p.local_path) / name
            system.open_path(str(target.parent if target.exists() else p.local_path))

    def _clear_activity(self) -> None:
        self.act.setRowCount(0)
        try:
            LOG_FILE.unlink()
        except OSError:
            pass

    def _load_activity(self) -> None:
        self._refresh_pair_filter()
        try:
            lines = LOG_FILE.read_text("utf-8").splitlines()[-800:]
        except OSError:
            return
        if len(lines) >= 800:
            try:
                LOG_FILE.write_text("\n".join(lines) + "\n", "utf-8")
            except OSError:
                pass
        self.act.setUpdatesEnabled(False)
        for ln in lines:
            try:
                self._add_row(*json.loads(ln))
            except (ValueError, TypeError):
                continue
        self.act.setUpdatesEnabled(True)

    # ----------------------------------------------------------- contas
    def _page_accounts(self) -> QWidget:
        w, v, top = self._page("Contas", "Contas do Google conectadas ao SyncScope.")
        top.addWidget(self._tool("Conectar conta do Google…", "plus", self.connect_account, primary=True))
        self.acc_lay = QVBoxLayout()
        self.acc_lay.setSpacing(10)
        v.addLayout(self.acc_lay)
        v.addStretch(1)
        note = lbl("O login é feito no navegador, direto no Google. O SyncScope guarda só a autorização "
                   "de acesso (token) em ~/.config/syncscope/rclone.conf, legível apenas pelo seu usuário.",
                   "muted", True)
        v.addWidget(note)
        return w

    def refresh_accounts(self) -> None:
        while self.acc_lay.count():
            it = self.acc_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for a in self.cfg.accounts:
            card = Card()
            h = QHBoxLayout(card)
            h.setContentsMargins(14, 12, 14, 12)
            h.setSpacing(14)
            ic = Avatar(44)
            ic.set_text(a.label)
            h.addWidget(ic, 0, Qt.AlignTop)
            card.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            col = QVBoxLayout()
            col.setSpacing(4)
            col.addWidget(lbl(a.label, "h2"))
            col.addWidget(lbl(a.email or "Google Drive", "muted"))
            q = self.quota.get(a.id)
            bar = SmoothProgress()
            bar.setFixedHeight(5)
            qt = lbl("Consultando espaço…", "muted")
            if q and q.get("total"):
                bar.setRange(0, 1000)
                bar.setValue(int(q.get("used", 0) * 1000 / q["total"]))
                qt.setText(f"{human_bytes(q.get('used', 0))} usados de {human_bytes(q['total'])}"
                           + (f" · {human_bytes(q.get('trashed', 0))} na lixeira" if q.get("trashed") else ""))
            elif q is not None:
                bar.hide()
                qt.setText("Espaço ilimitado ou indisponível" if q else "Não foi possível consultar o espaço")
            col.addWidget(bar)
            col.addWidget(qt)
            n = sum(1 for p in self.cfg.pairs if p.account_id == a.id)
            col.addWidget(lbl(plural(n, "pasta sincronizada", "pastas sincronizadas"), "muted"))
            h.addLayout(col, 1)
            rm = QPushButton("  Desconectar")
            rm.setIcon(icon("x", C["text"], 16))
            rm.setObjectName("danger")
            rm.clicked.connect(lambda _=False, acc=a: self.remove_account(acc))
            h.addWidget(rm, 0, Qt.AlignTop)
            self.acc_lay.addWidget(card)
            if a.id not in self.quota:
                self._fetch_quota(a)
        if not self.cfg.accounts:
            self.acc_lay.addWidget(lbl("Nenhuma conta conectada.", "muted"))
        self._update_side_account()

    def _fetch_quota(self, a: Account) -> None:
        if not self.rc:
            return
        self.quota[a.id] = None
        call = RcloneCall(self.rc, ["about", f"{a.remote}:", "--json"], self)

        def done(code, out, err, acc=a):
            try:
                self.quota[acc.id] = json.loads(out) if code == 0 else {}
            except ValueError:
                self.quota[acc.id] = {}
            self.refresh_accounts()
        call.done.connect(done)
        self._calls.append(call.start())

    def _update_side_account(self) -> None:
        if not self.cfg.accounts:
            self.side_name.setText("Sem conta")
            self.side_acc.setText("Clique para conectar")
            self.side_avatar.set_text("?")
            self.side_quota.hide()
            self.side_quota_txt.hide()
            self._update_tiles()
            return
        a = self.cfg.accounts[0]
        extra = f"  (+{len(self.cfg.accounts) - 1})" if len(self.cfg.accounts) > 1 else ""
        self.side_name.setText(a.label + extra)
        self.side_acc.setText(a.email or "Google Drive")
        self.side_avatar.set_text(a.label)
        q = self.quota.get(a.id) or {}
        if q.get("total"):
            self.side_quota.show()
            self.side_quota_txt.show()
            self.side_quota.setRange(0, 1000)
            self.side_quota.setValue(int(q.get("used", 0) * 1000 / q["total"]))
            self.side_quota_txt.setText(f"{human_bytes(q.get('used', 0))} de {human_bytes(q['total'])} usados")
        else:
            self.side_quota.hide()
            self.side_quota_txt.hide()
        self._update_tiles()

    def connect_account(self) -> None:
        if not self.rc:
            QMessageBox.warning(self, "rclone ausente", "Instale o rclone pela aba Diagnóstico primeiro.")
            self.nav_to("diag")
            return
        dlg = ConnectDialog(self.rc, self)

        def ok(remote, label):
            acc = Account.new(label, remote, "drive")
            acc.email, _name = fetch_google_identity(remote)
            self.cfg.accounts.append(acc)
            self.cfg.save()
            self.refresh_accounts()
            self.rebuild_cards()
        dlg.connected.connect(ok)
        dlg.exec()

    def remove_account(self, a: Account) -> None:
        pairs = [p for p in self.cfg.pairs if p.account_id == a.id]
        msg = f"Desconectar a conta “{a.label}”?"
        if pairs:
            msg += f"\n\n{len(pairs)} pasta(s) deixarão de ser sincronizadas. Nenhum arquivo será apagado."
        if QMessageBox.question(self, "Desconectar conta", msg) != QMessageBox.Yes:
            return
        for p in pairs:
            self.mgr.remove_pair(p.id)
        self.cfg.accounts = [x for x in self.cfg.accounts if x.id != a.id]
        self.cfg.save()
        remove_remote(a.remote)
        self.quota.pop(a.id, None)
        self.refresh_accounts()
        self.rebuild_cards()

    # ------------------------------------------------------ diagnóstico
    def _page_diag(self) -> QWidget:
        w, v, top = self._page("Diagnóstico", "Verifica o sistema, as dependências e os erros recentes.")
        top.addWidget(self._tool("Copiar relatório", "copy", self._copy_report))
        top.addWidget(self._tool("Atualizar", "sync", self.refresh_diag))
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("scrollinner")
        inner.setStyleSheet("#scrollinner{background:transparent}")
        self.diag_lay = QVBoxLayout(inner)
        self.diag_lay.setContentsMargins(0, 0, 6, 0)
        self.diag_lay.setSpacing(12)
        sc.setWidget(inner)
        v.addWidget(sc, 1)
        return w

    def _section(self, title: str) -> QGridLayout:
        box = QFrame()
        box.setObjectName("panel")
        v = QVBoxLayout(box)
        v.setContentsMargins(16, 12, 16, 14)
        v.setSpacing(8)
        v.addWidget(lbl(title, "h2"))
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(7)
        g.setColumnStretch(2, 1)
        v.addLayout(g)
        self.diag_lay.addWidget(box)
        return g

    def _diag_row(self, g: QGridLayout, r: int, ok: bool | None, name: str, detail: str) -> None:
        col = C["muted"] if ok is None else (C["ok"] if ok else C["warn"])
        g.addWidget(icon_label("info" if ok is None else ("check" if ok else "alert"), col, 16), r, 0)
        g.addWidget(lbl(name), r, 1)
        d = lbl(detail, "muted", True)
        d.setTextInteractionFlags(Qt.TextSelectableByMouse)
        g.addWidget(d, r, 2)

    def refresh_diag(self) -> None:
        while self.diag_lay.count():
            it = self.diag_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.distro = system.detect_distro()
        g = self._section("Sistema")
        sess = os.environ.get("XDG_SESSION_TYPE", "?")
        de = os.environ.get("XDG_CURRENT_DESKTOP", "?")
        rows = [(None, "Distribuição", f"{self.distro.name}  ·  família {self.distro.family}  ·  "
                                        f"gerenciador {self.distro.pkg or 'desconhecido'}"),
                (None, "Kernel", platform.release()),
                (None, "Sessão", f"{sess} · {de}"),
                (None, "Executável", os.environ.get("APPIMAGE") or system.exec_path())]
        for i, r in enumerate(rows):
            self._diag_row(g, i, *r)

        g = self._section("Motor de sincronização (rclone)")
        if self.rc:
            new = self.rc.at_least(1, 66)
            self._diag_row(g, 0, new, "Em uso", f"v{self.rc.vstr} ({self.rc.origin}) — {self.rc.path}")
            if not new:
                self._diag_row(g, 1, False, "Recursos",
                               "Versão antiga: o modo bidirecional funciona, mas sem recuperação automática "
                               "de conflitos e interrupções. A versão embutida no AppImage é recomendada.")
            for i, r in enumerate([x for x in self.rc_all if x.path != self.rc.path]):
                self._diag_row(g, 2 + i, None, "Também encontrado", f"v{r.vstr} ({r.origin}) — {r.path}")
        else:
            self._diag_row(g, 0, False, "rclone", "Não encontrado. Instale pelo botão abaixo.")
        r = g.rowCount()
        choice = QComboBox()
        for k, t in (("auto", "Automático (mais novo)"), ("bundled", "Sempre o embutido"),
                     ("system", "Sempre o do sistema")):
            choice.addItem(t, k)
        choice.setCurrentIndex(max(0, choice.findData(self.cfg.settings.rclone_choice)))
        choice.currentIndexChanged.connect(lambda _: self._set_rclone_choice(choice.currentData()))
        g.addWidget(lbl("Preferência"), r, 1)
        g.addWidget(choice, r, 2, Qt.AlignLeft)

        g = self._section("Dependências")
        deps = system.check_dependencies()
        if not self.rc:
            deps.insert(0, ("rclone", "rclone", False, "Motor de sincronização."))
        missing = [k for k, _, ok, _ in deps if not ok and k != "inotify"]
        for i, (k, name, ok, det) in enumerate(deps):
            self._diag_row(g, i, ok, name, det)
        r = g.rowCount()
        btns = QHBoxLayout()
        inst = QPushButton("  Instalar o que falta")
        inst.setObjectName("primary")
        inst.setIcon(icon("down", C["text"]))
        cmd = system.install_command(self.distro, missing) if missing else None
        inst.setEnabled(bool(cmd))
        inst.setToolTip(" ".join(cmd[2:]) if cmd else "Nada a instalar")
        inst.clicked.connect(lambda: self._run_root(cmd, "Instalando dependências"))
        btns.addWidget(inst)
        if system.inotify_limit() < 524288:
            raise_btn = QPushButton("Aumentar limite de monitoramento")
            raise_btn.clicked.connect(lambda: self._run_root(system.raise_inotify_command(),
                                                             "Aumentando limite"))
            btns.addWidget(raise_btn)
        btns.addStretch(1)
        g.addLayout(btns, r, 1, 1, 2)

        g = self._section("Monitoramento de pastas")
        self._diag_row(g, 0, self.mgr.watcher.available, "inotify",
                       f"{self.mgr.watcher.watch_count} subpasta(s) monitorada(s)"
                       if self.mgr.watcher.available else "Indisponível — usando somente o intervalo.")

        g = self._section("Erros recentes")
        errs = [(p, p.last_message) for p in self.cfg.pairs if p.last_result == "erro"]
        for pid, lst in self.mgr.errors.items():
            p = self.cfg.pair(pid)
            for e in lst[-3:]:
                if p and (p, e) not in errs:
                    errs.append((p, e))
        if not errs:
            self._diag_row(g, 0, True, "Nenhum erro", "Todas as pastas sincronizaram sem problemas.")
        for i, (p, e) in enumerate(errs[:12]):
            self._diag_row(g, i, False, p.name, e)
        self.diag_lay.addStretch(1)

    def _set_rclone_choice(self, k: str) -> None:
        self.cfg.settings.rclone_choice = k
        self.cfg.save()
        self.rc, self.rc_all = detect_rclone(k)
        self.mgr.set_rclone(self.rc)
        QTimer.singleShot(0, self.refresh_diag)
        self._update_banner()

    def _run_root(self, cmd: list[str] | None, title: str) -> None:
        if not cmd:
            return
        proc = QProcess(self)
        env = QProcessEnvironment()
        for k, v in system.clean_env().items():
            env.insert(k, v)
        proc.setProcessEnvironment(env)
        proc.setProcessChannelMode(QProcess.MergedChannels)

        def done(code, _s):
            out = bytes(proc.readAll()).decode("utf-8", "replace")
            if code == 0:
                QMessageBox.information(self, title, "Concluído.")
            elif code in (126, 127):
                QMessageBox.warning(self, title, "A autorização foi cancelada ou o pkexec não está disponível.")
            else:
                QMessageBox.warning(self, title, "Falhou:\n\n" + out[-1500:])
            self.rc, self.rc_all = detect_rclone(self.cfg.settings.rclone_choice)
            self.mgr.set_rclone(self.rc)
            self._update_banner()
            self._update_header()
            self.refresh_diag()
        proc.finished.connect(done)
        proc.start(cmd[0], cmd[1:])
        self._calls.append(proc)

    def _copy_report(self) -> None:
        d = system.detect_distro()
        lines = [f"{APP_NAME} {APP_VERSION}", f"Distro: {d.name} ({d.family})", f"Kernel: {platform.release()}",
                 f"Sessão: {os.environ.get('XDG_SESSION_TYPE', '?')} / {os.environ.get('XDG_CURRENT_DESKTOP', '?')}",
                 f"rclone: {self.rc.text if self.rc else 'não encontrado'}"]
        for k, n, ok, det in system.check_dependencies():
            lines.append(f"[{'ok' if ok else 'FALTA'}] {n} — {det}")
        for p in self.cfg.pairs:
            lines.append(f"Pasta {p.name}: modo={p.mode} resultado={p.last_result} msg={p.last_message}")
        QGuiApplication.clipboard().setText("\n".join(lines))
        self._notify("Relatório copiado", "Cole onde quiser (Ctrl+V).", False)

    # --------------------------------------------------- configurações
    def _page_settings(self) -> QWidget:
        w, v, _ = self._page("Configurações")
        s = self.cfg.settings
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        inner = QWidget()
        inner.setObjectName("scrollinner")
        inner.setStyleSheet("#scrollinner{background:transparent}")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(0, 6, 6, 10)
        lay.setSpacing(0)
        sc.setWidget(inner)
        v.addWidget(sc, 1)
        form = FormLayout()
        lay.addWidget(form)
        lay.addStretch(1)

        def chk(text, val):
            c = QCheckBox(text)
            c.setChecked(val)
            c.toggled.connect(self._save_settings)
            return c

        def spin(lo, hi, val, suffix=""):
            sp = QSpinBox()
            sp.setRange(lo, hi)
            sp.setValue(val)
            sp.setSuffix(suffix)
            sp.setFixedWidth(120)
            sp.valueChanged.connect(self._save_settings)
            return sp

        form.section("Inicialização")
        self.cb_auto = chk("Iniciar o SyncScope junto com o sistema", s.autostart or system.autostart_enabled())
        form.row("Ao entrar na sessão", self.cb_auto,
                 "Abre sozinho quando você faz login no Plasma e já começa a sincronizar.")
        self.cb_min = chk("Iniciar minimizado na bandeja do sistema", s.start_minimized)
        form.row("", self.cb_min, "A janela não aparece; o SyncScope fica só como ícone na bandeja.")

        form.section("Bandeja do sistema")
        self.cb_tray = chk("Fechar a janela mantém o SyncScope na bandeja", s.close_to_tray)
        form.row("Ao fechar", self.cb_tray, "Fechar não interrompe a sincronização. Para sair, use o menu da bandeja.")
        self.cb_mintray = chk("Minimizar envia para a bandeja", s.minimize_to_tray)
        form.row("Ao minimizar", self.cb_mintray,
                 "A janela some da barra de tarefas e fica só o ícone na bandeja.")
        self.cb_notify = chk("Mostrar notificações de erros e conflitos", s.notify)
        form.row("Notificações", self.cb_notify)
        self.tray_msg = InlineMessage()
        form.widget_row(self.tray_msg)

        form.section("Aparência")
        self.theme_box = QComboBox()
        for k, t in (("auto", "Automático (segue o Plasma)"), ("light", "Breeze Claro"), ("dark", "Breeze Escuro")):
            self.theme_box.addItem(t, k)
        self.theme_box.setCurrentIndex(max(0, self.theme_box.findData(s.theme)))
        self.theme_box.currentIndexChanged.connect(self._theme_changed)
        form.row("Tema", self.theme_box, "No automático, as cores e a cor de destaque acompanham o tema do Plasma.")
        self.theme_msg = InlineMessage()
        form.widget_row(self.theme_msg)

        form.section("Atualizações")
        self.cb_upd = chk("Procurar atualizações automaticamente", s.check_updates)
        form.row("GitHub", self.cb_upd, "Ao abrir e uma vez por dia, o SyncScope confere se há versão nova "
                                        "publicada no GitHub. Nada é baixado sem você pedir.")
        upd_row = QWidget()
        ul = QHBoxLayout(upd_row)
        ul.setContentsMargins(0, 0, 0, 0)
        ul.setSpacing(10)
        self.upd_btn_cfg = QPushButton("  Verificar agora")
        self.upd_btn_cfg.setIcon(icon("sync", C["text"], 16))
        self.upd_btn_cfg.clicked.connect(lambda: self.check_updates(manual=True))
        self.upd_status_cfg = lbl(f"Versão instalada: {APP_VERSION}", "small")
        ul.addWidget(self.upd_btn_cfg)
        ul.addWidget(self.upd_status_cfg, 1)
        form.row("", upd_row)

        form.section("Desempenho")
        self.sp_par = spin(1, 6, s.max_parallel)
        self.sp_tr = spin(1, 32, s.transfers)
        self.le_up = QLineEdit(s.bw_up)
        self.le_up.setPlaceholderText("Sem limite")
        self.le_down = QLineEdit(s.bw_down)
        self.le_down.setPlaceholderText("Sem limite")
        for le in (self.le_up, self.le_down):
            le.setFixedWidth(120)
            le.editingFinished.connect(self._save_settings)
        form.row("Pastas ao mesmo tempo", self.sp_par)
        form.row("Arquivos em paralelo", self.sp_tr, "Mais = mais rápido, mas usa mais internet.")
        form.row("Limite de envio", self.le_up, "Ex.: 500K, 2M.")
        form.row("Limite de download", self.le_down, "Ex.: 10M.")

        form.section("Segurança")
        self.sp_del = spin(5, 100, s.max_delete_pct, " %")
        form.row("Trava contra exclusões", self.sp_del,
                 "No modo bidirecional, a sincronização para se for apagar mais que esta porcentagem dos arquivos.")
        note = lbl("Itens apagados no Drive vão para a lixeira do Google. No modo “Espelho do Drive”, "
                   "os apagados no computador vão para ~/.local/share/syncscope/lixeira.", "small", True)
        form.widget_row(note)
        self._update_tray_hint()
        return w

    def _theme_changed(self, *_):
        self.cfg.settings.theme = self.theme_box.currentData()
        self.cfg.save()
        _disconnect(self.theme_msg.btn.clicked)
        self.theme_msg.set_message("info", "O novo tema é aplicado quando o SyncScope reinicia.", "Reiniciar agora")
        self.theme_msg.btn.clicked.connect(self.restart)
        self.theme_msg.animate_show()

    def restart(self) -> None:
        """Reinicia o app: um shell espera este processo terminar e abre de novo."""
        import sys
        exe = running_appimage()
        cmd = [exe] if exe else [sys.executable, "-m", "syncscope"]
        script = 'while kill -0 "$1" 2>/dev/null; do sleep 0.3; done; shift; exec "$@"'
        proc = QProcess()
        env = QProcessEnvironment()
        for k, v in (system.clean_env() if exe else os.environ).items():
            env.insert(k, v)
        proc.setProcessEnvironment(env)
        proc.setProgram("/bin/sh")
        proc.setArguments(["-c", script, "sh", str(os.getpid())] + cmd)
        proc.startDetached()
        self.quit()

    # ------------------------------------------------------ atualizações
    def _setup_updates(self) -> None:
        self.updates = UpdateChecker(self)
        self.updates.finished.connect(self._update_result)
        self._manual_check = False
        self._update_info: UpdateInfo | None = None
        self._downloader: UpdateDownloader | None = None
        self._notified_version = ""
        self._auto_check = AutoCheck(self.updates, lambda: self.cfg.settings.check_updates, self)

    def _set_update_status(self, text: str) -> None:
        for name in ("upd_status_cfg", "upd_status_about"):
            if hasattr(self, name):
                getattr(self, name).setText(text)

    def check_updates(self, manual: bool = True) -> None:
        if self._downloader:
            return
        self._manual_check = self._manual_check or manual
        self._set_update_status("Procurando atualizações no GitHub…")
        for b in (self.upd_btn_cfg, self.upd_btn_about):
            b.setEnabled(False)
        self.updates.check()

    def _update_result(self, info, error: str) -> None:
        manual, self._manual_check = self._manual_check, False
        for b in (self.upd_btn_cfg, self.upd_btn_about):
            b.setEnabled(True)
        when = time.strftime("%H:%M")
        if error:
            self._set_update_status(f"Não foi possível verificar ({when}): {error}")
            if manual:
                self.update_banner.set_message("warning", f"Não foi possível procurar atualizações: {error}",
                                               closable=True)
                _disconnect(self.update_banner.btn.clicked)
                self.update_banner.animate_show()
            return
        if not info:
            self._update_info = None
            self._set_update_status(f"Você está usando a versão mais recente ({APP_VERSION}) · verificado às {when}")
            self.tray_update.setText("Verificar atualizações")
            if manual:
                self._notify("SyncScope está atualizado", f"Versão {APP_VERSION} é a mais recente.", False)
            return
        self._update_info = info
        if info.version == self.cfg.settings.skipped_version and not manual:
            self._set_update_status(f"Versão {info.version} disponível (ignorada)")
            return
        self._set_update_status(f"Nova versão disponível: {info.version} (instalada: {APP_VERSION})")
        self.tray_update.setText(f"Atualizar para a versão {info.version}…")
        _disconnect(self.tray_update.triggered)
        self.tray_update.triggered.connect(lambda: (self.show_window(), self.start_update()))
        action = "Atualizar agora" if can_self_update() and info.url else "Ver no GitHub"
        self.update_banner.set_message("info", f"<b>SyncScope {info.version}</b> está disponível "
                                       f"(você tem a {APP_VERSION}).", action, closable=True)
        _disconnect(self.update_banner.btn.clicked)
        self.update_banner.btn.clicked.connect(self.start_update)
        self.update_banner.animate_show()
        self.nav.set_badge("sobre", "1", C["accent"])
        if self._notified_version != info.version:
            self._notified_version = info.version
            self._notify("Atualização disponível", f"SyncScope {info.version} está disponível no GitHub.", False)

    def start_update(self) -> None:
        info = self._update_info
        if not info:
            return
        if not (can_self_update() and info.url):
            system.open_path(info.page)
            return
        notes = info.notes.strip()
        if len(notes) > 900:
            notes = notes[:900] + "…"
        box = QMessageBox(self)
        box.setWindowTitle("Atualizar o SyncScope")
        box.setIcon(QMessageBox.Information)
        box.setText(f"Atualizar da versão {APP_VERSION} para a {info.version}?")
        box.setInformativeText("O novo AppImage será baixado do GitHub e substituirá o atual "
                               f"({running_appimage()}). As pastas e contas continuam as mesmas.")
        if notes:
            box.setDetailedText(notes)
        upd = box.addButton("Baixar e atualizar", QMessageBox.AcceptRole)
        skip = box.addButton("Ignorar esta versão", QMessageBox.DestructiveRole)
        box.addButton("Agora não", QMessageBox.RejectRole)
        box.setDefaultButton(upd)
        box.exec()
        if box.clickedButton() is skip:
            self.cfg.settings.skipped_version = info.version
            self.cfg.save()
            self.update_banner.animate_hide()
            self.nav.set_badge("sobre", "")
            return
        if box.clickedButton() is not upd:
            return
        self._downloader = UpdateDownloader(info, self)
        self._downloader.progress.connect(self._update_progress)
        self._downloader.finished.connect(self._update_installed)
        self.update_banner.set_message("info", f"Baixando o SyncScope {info.version}…", "Cancelar")
        _disconnect(self.update_banner.btn.clicked)
        self.update_banner.btn.clicked.connect(self._downloader.cancel)
        self.update_banner.animate_show()
        self.nav_to("pastas")
        self._downloader.start()

    def _update_progress(self, got: int, total: int) -> None:
        if total > 0:
            txt = f"Baixando o SyncScope {self._update_info.version}…  {got * 100 // total}%  " \
                  f"({human_bytes(got)} de {human_bytes(total)})"
        else:
            txt = f"Baixando o SyncScope {self._update_info.version}…  {human_bytes(got)}"
        self.update_banner.text.setText(txt)
        self._set_update_status(txt)

    def _update_installed(self, ok: bool, msg: str) -> None:
        self._downloader = None
        _disconnect(self.update_banner.btn.clicked)
        if not ok:
            self.update_banner.set_message("error", f"A atualização falhou: {msg}", "Tentar de novo", closable=True)
            self.update_banner.btn.clicked.connect(self.start_update)
            self._set_update_status(f"A atualização falhou: {msg}")
            return
        v = self._update_info.version
        self.update_banner.set_message("positive", f"SyncScope {v} instalado. Reinicie para usar a nova versão.",
                                       "Reiniciar agora", closable=True)
        self.update_banner.btn.clicked.connect(self.restart)
        self._set_update_status(f"Versão {v} instalada — reinicie o SyncScope para usar.")
        self.nav.set_badge("sobre", "")
        self.tray_update.setText("Reiniciar para concluir a atualização")
        _disconnect(self.tray_update.triggered)
        self.tray_update.triggered.connect(self.restart)
        self._notify("Atualização instalada", f"Reinicie o SyncScope para usar a versão {v}.", False)

    def _update_tray_hint(self) -> None:
        if not hasattr(self, "tray_msg"):
            return
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_msg.set_message("warning", "Nenhuma bandeja do sistema foi encontrada nesta sessão. "
                                      "Com ela ausente, a janela continua aberta.")
            self.tray_msg.animate_show()
        elif self.cb_mintray.isChecked() and os.environ.get("XDG_SESSION_TYPE") == "wayland":
            self.tray_msg.set_message("info", "No Wayland, use o botão “Minimizar para a bandeja” no topo da barra lateral ou feche a janela "
                                      "para mandar o SyncScope à bandeja: o Plasma não avisa os apps quando "
                                      "eles são minimizados pela barra de título.")
            self.tray_msg.animate_show()
        else:
            self.tray_msg.animate_hide()

    def _save_settings(self, *_):
        s = self.cfg.settings
        s.autostart = self.cb_auto.isChecked()
        s.start_minimized = self.cb_min.isChecked()
        s.close_to_tray = self.cb_tray.isChecked()
        s.minimize_to_tray = self.cb_mintray.isChecked()
        s.notify = self.cb_notify.isChecked()
        s.max_parallel = self.sp_par.value()
        s.transfers = self.sp_tr.value()
        s.bw_up = self.le_up.text().strip()
        s.bw_down = self.le_down.text().strip()
        s.max_delete_pct = self.sp_del.value()
        s.check_updates = self.cb_upd.isChecked()
        self.cfg.save()
        system.set_autostart(s.autostart)
        if hasattr(self, "tray_auto"):
            self.tray_auto.blockSignals(True)
            self.tray_auto.setChecked(s.autostart)
            self.tray_auto.blockSignals(False)
        self._update_tray_hint()

    def set_autostart(self, on: bool) -> None:
        self.cb_auto.setChecked(on)      # dispara _save_settings

    # ------------------------------------------------------------ sobre
    def _page_about(self) -> QWidget:
        w, outer, _ = self._page("Sobre")
        v = QVBoxLayout()
        v.setAlignment(Qt.AlignCenter)
        v.setSpacing(6)
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(128, 128))
        logo.setAlignment(Qt.AlignCenter)
        v.addWidget(logo)
        t = lbl("SyncScope", "h1")
        t.setStyleSheet("font-size: 20pt;")
        t.setAlignment(Qt.AlignCenter)
        v.addWidget(t)
        for text, name in ((f"Versão {APP_VERSION}", "muted"),
                           ("Sincronização de pastas e discos com o Google Drive para Linux", None),
                           ("", None),
                           ("Desenvolvido por Samuel Gomes", "h2"),
                           ("", None),
                           ("Motor de sincronização: rclone (licença MIT)", "muted"),
                           ("Interface: Qt / PySide6 (LGPL) · visual no padrão Breeze do KDE Plasma", "muted")):
            l = lbl(text, name)
            l.setAlignment(Qt.AlignCenter)
            v.addWidget(l)
        v.addSpacing(14)
        self.upd_btn_about = QPushButton("  Verificar atualizações")
        self.upd_btn_about.setIcon(icon("sync", C["text"], 16))
        self.upd_btn_about.clicked.connect(lambda: self.check_updates(manual=True))
        v.addWidget(self.upd_btn_about, 0, Qt.AlignCenter)
        self.upd_status_about = lbl("", "small")
        self.upd_status_about.setAlignment(Qt.AlignCenter)
        v.addWidget(self.upd_status_about)
        gh = QPushButton("Projeto no GitHub")
        gh.setObjectName("link")
        gh.setCursor(Qt.PointingHandCursor)
        gh.clicked.connect(lambda: system.open_path(PROJECT_PAGE))
        v.addWidget(gh, 0, Qt.AlignCenter)
        outer.addStretch(1)
        outer.addLayout(v)
        outer.addStretch(2)
        return w

    # ------------------------------------------------------------ bandeja
    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(QIcon(tray_pixmap("check")), self)
        self.tray.setToolTip(APP_NAME)
        m = QMenu()
        self.tray_status = m.addAction(menu_icon("check"), "Tudo sincronizado")
        self.tray_status.setEnabled(False)
        m.addSeparator()
        self.tray_show = m.addAction(menu_icon("tray"), "Mostrar janela", self.toggle_window)
        m.addAction(menu_icon("sync"), "Sincronizar tudo", lambda: self.mgr.sync_all(manual=True))
        self.tray_pause = m.addAction(menu_icon("pause"), "Pausar sincronização",
                                      lambda: self.mgr.pause_all(not self.cfg.settings.paused))
        m.addAction(menu_icon("plus"), "Adicionar pasta ou disco…", lambda: (self.show_window(), self.add_pair()))
        m.addSeparator()
        self.tray_auto = m.addAction("Iniciar com o sistema")
        self.tray_auto.setCheckable(True)
        self.tray_auto.setChecked(self.cfg.settings.autostart)
        self.tray_auto.toggled.connect(self.set_autostart)
        m.addAction(menu_icon("gear"), "Configurações…", lambda: (self.show_window(), self.nav_to("config")))
        self.tray_update = m.addAction(menu_icon("down"), "Verificar atualizações",
                                       lambda: self.check_updates(manual=True))
        m.addSeparator()
        m.addAction(menu_icon("power"), "Sair", self.quit)
        m.aboutToShow.connect(self._refresh_tray_menu)
        self._tray_menu = m
        self.tray.setContextMenu(m)
        self.tray.activated.connect(self._tray_activated)
        self._tray_state = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _tray_activated(self, reason) -> None:
        # clique esquerdo no ícone da bandeja do Plasma: mostra/oculta a janela
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.toggle_window()
        elif reason == QSystemTrayIcon.MiddleClick:
            self.mgr.sync_all(manual=True)

    def _refresh_tray_menu(self) -> None:
        self.tray_show.setText("Ocultar janela" if self.isVisible() and not self.isMinimized() else "Mostrar janela")

    def _update_tray(self, state: str, text: str) -> None:
        if not hasattr(self, "tray"):
            return
        self.tray.setToolTip(f"SyncScope — {text}")
        self.tray_status.setText(text)
        self.tray_status.setIcon(menu_icon(state if state in ("sync", "pause", "alert", "check") else "cloud"))
        paused = self.cfg.settings.paused
        self.tray_pause.setText("Retomar sincronização" if paused else "Pausar sincronização")
        self.tray_pause.setIcon(menu_icon("play" if paused else "pause"))
        if state == self._tray_state:
            return
        self._tray_state = state
        self.tray.setIcon(QIcon(tray_pixmap(state)))

    def _notify(self, title: str, text: str, error: bool) -> None:
        if self.tray.isVisible() and (self.cfg.settings.notify or not error):
            self.tray.showMessage(title, text, QSystemTrayIcon.Warning if error else QSystemTrayIcon.Information, 6000)

    def show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def toggle_window(self) -> None:
        if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
            self.hide_to_tray()
        else:
            self.show_window()

    def hide_to_tray(self) -> None:
        if not self.tray.isVisible():
            self.showMinimized()
            return
        self.hide()
        if not getattr(self, "_told", False):
            self._told = True
            self._notify("SyncScope continua rodando",
                         "A sincronização segue na bandeja do sistema. Clique no ícone para abrir.", False)

    def changeEvent(self, e) -> None:
        super().changeEvent(e)
        if (e.type() == QEvent.WindowStateChange and self.isMinimized()
                and self.cfg.settings.minimize_to_tray and self.tray.isVisible()):
            QTimer.singleShot(0, self.hide_to_tray)

    def closeEvent(self, e) -> None:
        if self.cfg.settings.close_to_tray and self.tray.isVisible() and not getattr(self, "_quitting", False):
            e.ignore()
            self.hide_to_tray()
            return
        self.quit()

    def quit(self) -> None:
        self._quitting = True
        self._flush_activity()
        self.mgr.shutdown()
        self.cfg.save()
        self.tray.hide()
        QApplication.quit()
