"""Verificação de atualizações pelo GitHub e atualização do próprio AppImage.

Fontes, nesta ordem (vale a versão mais nova encontrada):
1. Releases do GitHub (última release publicada, com um arquivo .AppImage anexado)
2. Arquivo releases/latest.json no branch padrão do repositório

Quando o app roda como AppImage, a versão nova é baixada ao lado do arquivo atual,
conferida pelo SHA256 e colocada no lugar dele; o app então reinicia.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, Signal, QUrl, QTimer
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply, QNetworkProxyFactory

from .config import APP_VERSION

REPO = "samgomes-tools/SyncScope"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
LATEST_JSON = f"https://raw.githubusercontent.com/{REPO}/HEAD/releases/latest.json"
PROJECT_PAGE = f"https://github.com/{REPO}"


def parse_version(v: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", (v or "").split("-")[0])
    return tuple(int(x) for x in nums[:4]) or (0,)


def is_newer(remote: str, local: str = APP_VERSION) -> bool:
    return parse_version(remote) > parse_version(local)


@dataclass
class UpdateInfo:
    version: str
    url: str            # link direto do .AppImage
    page: str           # página para abrir no navegador
    notes: str = ""
    sha256: str = ""
    size: int = 0


def running_appimage() -> str | None:
    """Caminho do AppImage em execução, se o app estiver rodando como AppImage."""
    p = os.environ.get("APPIMAGE")
    return p if p and os.path.isfile(p) else None


def can_self_update() -> bool:
    p = running_appimage()
    return bool(p) and os.access(os.path.dirname(p) or ".", os.W_OK)


def _request(url: str) -> QNetworkRequest:
    req = QNetworkRequest(QUrl(url))
    req.setRawHeader(b"User-Agent", f"SyncScope/{APP_VERSION}".encode())
    req.setAttribute(QNetworkRequest.RedirectPolicyAttribute, QNetworkRequest.NoLessSafeRedirectPolicy)
    req.setTransferTimeout(30_000)
    return req


class UpdateChecker(QObject):
    """Consulta o GitHub. Emite `finished(info_ou_None, erro)`."""
    finished = Signal(object, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        QNetworkProxyFactory.setUseSystemConfiguration(True)   # respeita o proxy do sistema
        self.net = QNetworkAccessManager(self)
        self._busy = False
        self._found: list[UpdateInfo] = []
        self._errors: list[str] = []
        self._pending = 0

    @property
    def busy(self) -> bool:
        return self._busy

    def check(self) -> None:
        if self._busy:
            return
        self._busy = True
        self._found, self._errors = [], []
        self._pending = 2
        r1 = self.net.get(_request(RELEASES_API))
        r1.setProperty("ss_kind", "api")
        r1.finished.connect(lambda r=r1: self._got(r))
        r2 = self.net.get(_request(LATEST_JSON))
        r2.setProperty("ss_kind", "json")
        r2.finished.connect(lambda r=r2: self._got(r))

    def _got(self, reply: QNetworkReply) -> None:
        kind = reply.property("ss_kind")
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) or 0
        data = bytes(reply.readAll())
        err = reply.error()
        reply.deleteLater()
        try:
            if err != QNetworkReply.NoError and status != 404:
                self._errors.append(reply.errorString())
            elif status == 200:
                info = self._parse_api(data) if kind == "api" else self._parse_json(data)
                if info:
                    self._found.append(info)
        except (ValueError, KeyError, TypeError) as e:
            self._errors.append(f"resposta inválida do GitHub ({e})")
        self._pending -= 1
        if self._pending == 0:
            self._busy = False
            best = max(self._found, key=lambda i: parse_version(i.version), default=None)
            if best and not is_newer(best.version):
                best = None
            # erro só conta se nenhuma das fontes respondeu
            error = "" if (self._found or not self._errors) else self._errors[0]
            self.finished.emit(best, error)

    @staticmethod
    def _parse_api(data: bytes) -> UpdateInfo | None:
        j = json.loads(data)
        if j.get("draft") or j.get("prerelease"):
            return None
        asset = next((a for a in j.get("assets", [])
                      if a.get("name", "").lower().endswith(".appimage") and "x86_64" in a["name"]), None) \
            or next((a for a in j.get("assets", []) if a.get("name", "").lower().endswith(".appimage")), None)
        digest = (asset or {}).get("digest") or ""
        return UpdateInfo(
            version=j.get("tag_name", "").lstrip("vV"),
            url=(asset or {}).get("browser_download_url", ""),
            page=j.get("html_url") or f"{PROJECT_PAGE}/releases",
            notes=j.get("body") or "",
            sha256=digest.split(":", 1)[1] if digest.startswith("sha256:") else "",
            size=(asset or {}).get("size", 0))

    @staticmethod
    def _parse_json(data: bytes) -> UpdateInfo | None:
        j = json.loads(data)
        return UpdateInfo(version=str(j["version"]).lstrip("vV"), url=j.get("url", ""),
                          page=j.get("page") or PROJECT_PAGE, notes=j.get("notes", ""),
                          sha256=j.get("sha256", ""), size=int(j.get("size", 0)))


class UpdateDownloader(QObject):
    """Baixa o AppImage novo e troca o arquivo em execução.

    progress(recebido, total) · finished(ok, mensagem)
    """
    progress = Signal(int, int)
    finished = Signal(bool, str)

    def __init__(self, info: UpdateInfo, parent=None) -> None:
        super().__init__(parent)
        self.info = info
        self.net = QNetworkAccessManager(self)
        self.target = running_appimage() or ""
        self.tmp = Path(self.target + ".download") if self.target else None
        self._fh = None
        self._hash = hashlib.sha256()
        self._reply: QNetworkReply | None = None

    def start(self) -> None:
        if not self.target or not self.info.url:
            self.finished.emit(False, "Atualização automática indisponível fora do AppImage.")
            return
        try:
            self._fh = open(self.tmp, "wb")
        except OSError as e:
            self.finished.emit(False, f"Sem permissão para gravar ao lado do AppImage: {e.strerror}")
            return
        req = _request(self.info.url)
        req.setTransferTimeout(60_000)
        self._reply = self.net.get(req)
        self._reply.readyRead.connect(self._read)
        self._reply.downloadProgress.connect(lambda a, b: self.progress.emit(int(a), int(b or self.info.size)))
        self._reply.finished.connect(self._done)

    def cancel(self) -> None:
        if self._reply:
            self._reply.abort()

    def _read(self) -> None:
        chunk = bytes(self._reply.readAll())
        self._hash.update(chunk)
        self._fh.write(chunk)

    def _fail(self, msg: str) -> None:
        if self._fh:
            self._fh.close()
        if self.tmp:
            self.tmp.unlink(missing_ok=True)
        self.finished.emit(False, msg)

    def _done(self) -> None:
        r = self._reply
        self._read()
        status = r.attribute(QNetworkRequest.HttpStatusCodeAttribute) or 0
        if r.error() != QNetworkReply.NoError:
            msg = "Download cancelado." if r.error() == QNetworkReply.OperationCanceledError else r.errorString()
            r.deleteLater()
            self._fail(msg)
            return
        r.deleteLater()
        self._fh.close()
        if status != 200:
            self._fail(f"O GitHub respondeu {status}.")
            return
        size = self.tmp.stat().st_size
        with open(self.tmp, "rb") as fh:
            head = fh.read(4)
        if head != b"\x7fELF" or size < 1_000_000:
            self._fail("O arquivo baixado não é um AppImage válido.")
            return
        if self.info.sha256 and self._hash.hexdigest().lower() != self.info.sha256.lower():
            self._fail("O arquivo baixado não confere com o SHA256 publicado. Nada foi alterado.")
            return
        try:
            os.chmod(self.tmp, 0o755)
            os.replace(self.tmp, self.target)     # troca atômica; o processo atual segue rodando
        except OSError as e:
            self._fail(f"Não foi possível substituir o AppImage: {e.strerror}")
            return
        self.finished.emit(True, self.target)


class AutoCheck(QObject):
    """Verifica ao abrir (com atraso) e depois a cada 24 h, se habilitado."""

    def __init__(self, checker: UpdateChecker, enabled_fn, parent=None) -> None:
        super().__init__(parent)
        self.checker, self.enabled_fn = checker, enabled_fn
        self.timer = QTimer(self)
        self.timer.setInterval(24 * 3600 * 1000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        QTimer.singleShot(15_000, self._tick)

    def _tick(self) -> None:
        if self.enabled_fn():
            self.checker.check()
