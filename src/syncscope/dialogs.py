"""Diálogos: conectar conta, adicionar/editar pasta e navegador do Drive."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from PySide6.QtCore import Qt, QProcess, Signal, QTimer
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                               QComboBox, QFileDialog, QTreeWidget, QTreeWidgetItem, QRadioButton,
                               QButtonGroup, QCheckBox, QSpinBox, QPlainTextEdit, QFrame,
                               QInputDialog, QMessageBox, QWidget, QGridLayout, QToolButton)

from .config import Config, SyncPair, Account, MODES, MODE_HELP, RCLONE_CONF
from .engine import RcloneInfo, RcloneCall, free_remote_name, remote_spec
from .theme import icon, pixmap, C
from . import system


def _row(*widgets, stretch_last=False) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(8)
    for w in widgets:
        h.addWidget(w)
    return h


def _label(text: str, name: str | None = None, wrap: bool = False) -> QLabel:
    l = QLabel(text)
    if name:
        l.setObjectName(name)
    l.setWordWrap(wrap)
    return l


class BaseDialog(QDialog):
    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(22, 20, 22, 18)
        self.lay.setSpacing(12)
        self.lay.addWidget(_label(title, "h1"))


# ------------------------------------------------------------ conta Google
class ConnectDialog(BaseDialog):
    """Executa `rclone config create` — o rclone abre o navegador para o login do Google."""
    connected = Signal(str, str)     # remote, label

    def __init__(self, rc: RcloneInfo, parent=None) -> None:
        super().__init__("Conectar conta do Google", parent)
        self.rc = rc
        self.setMinimumWidth(520)
        self.remote = free_remote_name()
        self.lay.addWidget(_label(
            "O navegador será aberto na página de login do Google. Entre na conta e "
            "autorize o acesso ao Drive. A senha nunca passa pelo SyncScope.", "muted", True))
        self.name = QLineEdit()
        self.name.setPlaceholderText("Ex.: Pessoal, Trabalho")
        self.lay.addWidget(_label("Nome da conta no SyncScope"))
        self.lay.addWidget(self.name)
        self.shared = QCheckBox("Usar um Drive compartilhado (de equipe) em vez do Meu Drive")
        self.lay.addWidget(self.shared)
        self.status = _label("", "muted", True)
        self.status.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.status.setOpenExternalLinks(False)
        self.status.linkActivated.connect(system.open_path)
        self.lay.addWidget(self.status)
        self.lay.addStretch(1)
        self.cancel_btn = QPushButton("Cancelar")
        self.go = QPushButton("Abrir login do Google")
        self.go.setObjectName("primary")
        self.go.setIcon(icon("external", "white"))
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(self.cancel_btn)
        h.addWidget(self.go)
        self.lay.addLayout(h)
        self.cancel_btn.clicked.connect(self.reject)
        self.go.clicked.connect(self._start)
        self.proc: QProcess | None = None
        self._out = ""

    def _start(self) -> None:
        self.go.setEnabled(False)
        self.name.setEnabled(False)
        self.status.setText("Aguardando o login no navegador…")
        args = ["config", "create", self.remote, "drive", "scope=drive",
                "--config", str(RCLONE_CONF)]
        if self.rc.at_least(1, 55):
            args += ["config_is_local=true"]
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        from PySide6.QtCore import QProcessEnvironment
        env = QProcessEnvironment()
        for k, v in system.clean_env().items():
            env.insert(k, v)
        self.proc.setProcessEnvironment(env)
        self.proc.readyRead.connect(self._read)
        self.proc.finished.connect(self._fin)
        self.proc.start(self.rc.path, args)

    def _read(self) -> None:
        self._out += bytes(self.proc.readAll()).decode("utf-8", "replace")
        m = re.search(r"(http://127\.0\.0\.1:\d+/auth\?state=\S+)", self._out)
        if m:
            url = m.group(1)
            self.status.setText(
                "Aguardando o login no navegador…<br>Se ele não abriu sozinho, "
                f"<a style='color:{C['accent']}' href='{url}'>clique aqui para abrir a página de login</a>.")

    def _fin(self, code, _s) -> None:
        from .engine import read_rclone_conf
        conf = read_rclone_conf().get(self.remote, {})
        if code == 0 and conf.get("token"):
            if self.shared.isChecked():
                self._pick_shared()
                return
            self._finish()
        else:
            tail = "\n".join(self._out.strip().splitlines()[-3:])
            self.status.setText(f"<span style='color:{C['err']}'>Não foi possível conectar.</span><br>{tail}")
            self.go.setEnabled(True)
            self.name.setEnabled(True)

    def _pick_shared(self) -> None:
        self.status.setText("Buscando drives compartilhados…")
        self._call = RcloneCall(self.rc, ["backend", "drives", f"{self.remote}:"], self)
        self._call.done.connect(self._got_drives)
        self._call.start()

    def _got_drives(self, code, out, err) -> None:
        try:
            drives = json.loads(out) if code == 0 else []
        except ValueError:
            drives = []
        if not drives:
            QMessageBox.information(self, "Drives compartilhados",
                                    "Nenhum Drive compartilhado foi encontrado. Será usado o Meu Drive.")
            self._finish()
            return
        names = [d.get("name", d.get("id")) for d in drives]
        choice, ok = QInputDialog.getItem(self, "Drive compartilhado", "Escolha o drive:", names, 0, False)
        if ok:
            d = drives[names.index(choice)]
            import configparser
            cp = configparser.RawConfigParser()
            cp.read(RCLONE_CONF, encoding="utf-8")
            cp.set(self.remote, "team_drive", d.get("id", ""))
            with open(RCLONE_CONF, "w", encoding="utf-8") as fh:
                cp.write(fh)
            if not self.name.text().strip():
                self.name.setText(choice)
        self._finish()

    def _finish(self) -> None:
        self.connected.emit(self.remote, self.name.text().strip() or "Google Drive")
        self.accept()

    def reject(self) -> None:
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(2000)
            from .engine import remove_remote
            remove_remote(self.remote)
        super().reject()


# --------------------------------------------------------- navegador Drive
class DriveBrowser(BaseDialog):
    def __init__(self, rc: RcloneInfo, acc: Account, start: str = "", parent=None) -> None:
        super().__init__("Escolher pasta no Drive", parent)
        self.rc, self.acc = rc, acc
        self.resize(560, 520)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemExpanded.connect(self._expand)
        self.tree.itemDoubleClicked.connect(lambda *_: self.accept())
        self.lay.addWidget(self.tree, 1)
        self.info = _label("", "muted")
        self.lay.addWidget(self.info)
        root = QTreeWidgetItem(self.tree, [acc.label + "  (raiz)"])
        root.setIcon(0, icon("drive", C["accent"]))
        root.setData(0, Qt.UserRole, ("", ""))
        root.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        self.tree.setCurrentItem(root)
        new_btn = QPushButton("Nova pasta")
        new_btn.setIcon(icon("plus"))
        new_btn.clicked.connect(self._mkdir)
        ok = QPushButton("Selecionar")
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        h = QHBoxLayout()
        h.addWidget(new_btn)
        h.addStretch(1)
        h.addWidget(cancel)
        h.addWidget(ok)
        self.lay.addLayout(h)
        self._calls = []
        root.setExpanded(True)

    def _expand(self, item: QTreeWidgetItem) -> None:
        if item.data(0, Qt.UserRole + 1):
            return
        item.setData(0, Qt.UserRole + 1, True)
        path, _ = item.data(0, Qt.UserRole)
        loading = QTreeWidgetItem(item, ["Carregando…"])
        loading.setDisabled(True)
        call = RcloneCall(self.rc, ["lsjson", remote_spec(self.acc, path), "--dirs-only",
                                    "--no-modtime", "--no-mimetype"], self)
        call.done.connect(lambda c, o, e, it=item: self._fill(it, c, o, e))
        self._calls.append(call.start())

    def _fill(self, item, code, out, err) -> None:
        item.takeChildren()
        if code != 0:
            item.setData(0, Qt.UserRole + 1, False)
            self.info.setText("Erro ao listar: " + (err.strip().splitlines() or ["desconhecido"])[-1][:160])
            return
        try:
            entries = sorted(json.loads(out), key=lambda e: e["Name"].lower())
        except (ValueError, KeyError):
            entries = []
        base, _ = item.data(0, Qt.UserRole)
        for e in entries:
            ch = QTreeWidgetItem(item, [e["Name"]])
            ch.setIcon(0, icon("folder", C["accent"]))
            ch.setData(0, Qt.UserRole, (f"{base}/{e['Name']}".strip("/"), e.get("ID", "")))
            ch.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        if not entries:
            item.setChildIndicatorPolicy(QTreeWidgetItem.DontShowIndicator)
        self.info.setText(f"{len(entries)} pasta(s)")

    def _mkdir(self) -> None:
        item = self.tree.currentItem() or self.tree.topLevelItem(0)
        name, ok = QInputDialog.getText(self, "Nova pasta", "Nome da pasta:")
        name = name.strip().strip("/")
        if not ok or not name:
            return
        base, _ = item.data(0, Qt.UserRole)
        path = f"{base}/{name}".strip("/")
        call = RcloneCall(self.rc, ["mkdir", remote_spec(self.acc, path)], self)

        def done(code, out, err, it=item):
            if code == 0:
                it.setData(0, Qt.UserRole + 1, False)
                it.setExpanded(False)
                it.setExpanded(True)
                self._expand(it)
            else:
                QMessageBox.warning(self, "Nova pasta", "Não foi possível criar a pasta.\n" + err[-300:])
        call.done.connect(done)
        self._calls.append(call.start())

    def selected(self) -> tuple[str, str]:
        item = self.tree.currentItem() or self.tree.topLevelItem(0)
        return item.data(0, Qt.UserRole)


# ------------------------------------------------------ adicionar/editar
class PairDialog(BaseDialog):
    def __init__(self, cfg: Config, rc: RcloneInfo | None, pair: SyncPair | None = None, parent=None) -> None:
        super().__init__("Editar pasta" if pair else "Adicionar pasta", parent)
        self.cfg, self.rc, self.edit = cfg, rc, pair
        self.setMinimumWidth(640)
        self.remote_id = pair.remote_id if pair else ""
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(10)

        self.acc = QComboBox()
        for a in cfg.accounts:
            self.acc.addItem(icon("drive", C["accent"]), f"{a.label}  {('· ' + a.email) if a.email else ''}", a.id)
        g.addWidget(_label("Conta"), 0, 0)
        g.addWidget(self.acc, 0, 1, 1, 2)

        self.local = QLineEdit()
        self.local.setPlaceholderText("/home/usuario/Documentos")
        pick = QPushButton("Escolher…")
        pick.setIcon(icon("folder"))
        pick.clicked.connect(self._pick_local)
        g.addWidget(_label("Pasta no computador"), 1, 0)
        g.addWidget(self.local, 1, 1)
        g.addWidget(pick, 1, 2)

        self.remote = QLineEdit()
        self.remote.setPlaceholderText("/Documentos  (vazio = raiz do Drive)")
        browse = QPushButton("Procurar…")
        browse.setIcon(icon("drive"))
        browse.clicked.connect(self._pick_remote)
        browse.setEnabled(rc is not None)
        g.addWidget(_label("Pasta no Google Drive"), 2, 0)
        g.addWidget(self.remote, 2, 1)
        g.addWidget(browse, 2, 2)
        g.setColumnStretch(1, 1)
        self.lay.addLayout(g)

        self.lay.addWidget(_label("Modo de sincronização", "h2"))
        self.modes = QButtonGroup(self)
        mode_box = QFrame()
        mode_box.setObjectName("panel")
        ml = QVBoxLayout(mode_box)
        ml.setContentsMargins(12, 10, 12, 10)
        ml.setSpacing(6)
        for key, title in MODES.items():
            rb = QRadioButton(title)
            rb.setProperty("mode", key)
            self.modes.addButton(rb)
            ml.addWidget(rb)
            d = _label(MODE_HELP[key], "muted", True)
            d.setContentsMargins(24, 0, 0, 4)
            ml.addWidget(d)
            rb.toggled.connect(self._mode_changed)
        self.lay.addWidget(mode_box)

        opts = QGridLayout()
        self.watch = QCheckBox("Sincronizar assim que algo mudar nesta pasta")
        self.watch.setChecked(True)
        opts.addWidget(self.watch, 0, 0, 1, 3)
        opts.addWidget(_label("Verificar o Drive a cada"), 1, 0)
        self.interval = QSpinBox()
        self.interval.setRange(0, 1440)
        self.interval.setSuffix(" min")
        self.interval.setSpecialValueText("somente manual")
        self.interval.setValue(5)
        opts.addWidget(self.interval, 1, 1)
        opts.setColumnStretch(2, 1)
        self.gdocs_lbl = _label("Documentos Google")
        self.gdocs = QComboBox()
        self.gdocs.addItem("Ignorar (não baixar)", "skip")
        self.gdocs.addItem("Baixar como Office (docx, xlsx, pptx)", "export")
        opts.addWidget(self.gdocs_lbl, 2, 0)
        opts.addWidget(self.gdocs, 2, 1, 1, 2)
        self.lay.addLayout(opts)

        self.adv_btn = QToolButton()
        self.adv_btn.setText("▸  Exclusões (arquivos e pastas que não serão sincronizados)")
        self.adv_btn.setCheckable(True)
        self.adv_btn.setStyleSheet(f"color:{C['accent']}; padding:2px 0;")
        self.lay.addWidget(self.adv_btn)
        self.excl = QPlainTextEdit()
        self.excl.setPlaceholderText("Um padrão por linha. Ex.: *.iso, Vídeos/, .cache/")
        self.excl.setFixedHeight(110)
        self.excl.setVisible(False)
        self.lay.addWidget(self.excl)
        self.adv_btn.toggled.connect(lambda on: (self.excl.setVisible(on), self.adv_btn.setText(
            ("▾" if on else "▸") + "  Exclusões (arquivos e pastas que não serão sincronizados)"), self.adjustSize()))

        self.err = _label("", None, True)
        self.err.setStyleSheet(f"color:{C['err']}")
        self.lay.addWidget(self.err)
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("Salvar" if pair else "Adicionar e sincronizar")
        ok.setObjectName("primary")
        ok.clicked.connect(self._ok)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(cancel)
        h.addWidget(ok)
        self.lay.addLayout(h)

        p = pair or SyncPair.new("", "", "")
        if pair:
            i = self.acc.findData(pair.account_id)
            self.acc.setCurrentIndex(max(0, i))
            self.local.setText(pair.local_path)
            self.remote.setText("/" + pair.remote_path)
            self.watch.setChecked(pair.watch)
            self.interval.setValue(pair.interval_min)
            self.gdocs.setCurrentIndex(max(0, self.gdocs.findData(pair.gdocs)))
        self.excl.setPlainText(p.excludes)
        for b in self.modes.buttons():
            if b.property("mode") == p.mode:
                b.setChecked(True)
        self.local.textEdited.connect(self._suggest_remote)
        self._remote_touched = bool(pair)
        self.remote.textEdited.connect(lambda *_: setattr(self, "_remote_touched", True))

    def _mode(self) -> str:
        b = self.modes.checkedButton()
        return b.property("mode") if b else "bi"

    def _mode_changed(self, *_):
        down = self._mode() in ("down", "mirror_down")
        self.gdocs.setVisible(down)
        self.gdocs_lbl.setVisible(down)
        self.watch.setEnabled(self._mode() != "down" and self._mode() != "mirror_down")

    def _pick_local(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Escolher pasta", self.local.text() or str(Path.home()))
        if d:
            self.local.setText(d)
            self._suggest_remote()

    def _suggest_remote(self, *_):
        if not self._remote_touched and self.local.text().strip():
            self.remote.setText("/" + Path(self.local.text().strip()).name)
            self.remote_id = ""

    def _pick_remote(self) -> None:
        acc = self.cfg.account(self.acc.currentData())
        if not acc or not self.rc:
            return
        dlg = DriveBrowser(self.rc, acc, parent=self)
        if dlg.exec():
            path, rid = dlg.selected()
            self.remote.setText("/" + path)
            self.remote_id = rid
            self._remote_touched = True

    def _ok(self) -> None:
        local = os.path.abspath(os.path.expanduser(self.local.text().strip())) if self.local.text().strip() else ""
        if not local:
            self.err.setText("Escolha a pasta do computador.")
            return
        if local in ("/", str(Path.home())) and self._mode() in ("bi", "mirror_down"):
            if QMessageBox.question(self, "Pasta muito grande",
                                    "Sincronizar a pasta pessoal inteira pode levar muito tempo e "
                                    "incluir arquivos de configuração. Continuar mesmo assim?") != QMessageBox.Yes:
                return
        for p in self.cfg.pairs:
            if self.edit and p.id == self.edit.id:
                continue
            a, b = Path(local), Path(p.local_path)
            if a == b or a in b.parents or b in a.parents:
                self.err.setText(f"Essa pasta se sobrepõe a outra já sincronizada: {p.local_path}")
                return
        if not self.acc.currentData():
            self.err.setText("Conecte uma conta do Google primeiro.")
            return
        remote = self.remote.text().strip().strip("/")
        mode = self._mode()
        if mode in ("mirror_up", "mirror_down"):
            alvo = "no Google Drive" if mode == "mirror_up" else "no computador"
            if QMessageBox.question(self, "Modo espelho",
                                    f"No modo espelho, arquivos que existem só {alvo} serão removidos "
                                    "para deixar os dois lados iguais. Continuar?") != QMessageBox.Yes:
                return
        p = self.edit or SyncPair.new(self.acc.currentData(), local, remote, mode)
        changed_target = (p.local_path != local or p.remote_path != remote or p.mode != mode
                          or p.account_id != self.acc.currentData())
        p.account_id = self.acc.currentData()
        p.local_path, p.remote_path, p.mode = local, remote, mode
        p.remote_id = self.remote_id
        p.watch = self.watch.isChecked()
        p.interval_min = self.interval.value()
        p.gdocs = self.gdocs.currentData()
        p.excludes = self.excl.toPlainText()
        if changed_target:
            p.resync_needed = True
            p.last_sync = 0
        self.pair = p
        self.accept()
