"""Motor de sincronização: conversa com o rclone via QProcess.

Detecta o rclone do sistema e o embutido no AppImage, usa o mais novo e
adapta os parâmetros à versão encontrada.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal, QTimer

from .config import (Account, SyncPair, Settings, RCLONE_CONF, BISYNC_WORKDIR,
                     FILTERS_DIR, LOCAL_TRASH)

ALWAYS_EXCLUDE = ["*.partial", ".~tmp~/**", "*.rclone_chunk*", ".SyncScope/**"]


# ---------------------------------------------------------------- rclone
@dataclass
class RcloneInfo:
    path: str
    version: tuple[int, int, int]
    text: str
    origin: str           # sistema | embutido | personalizado

    @property
    def vstr(self) -> str:
        return ".".join(map(str, self.version))

    def at_least(self, *v: int) -> bool:
        return self.version >= tuple(v)


def _probe(path: str, origin: str) -> RcloneInfo | None:
    try:
        out = subprocess.run([path, "version"], capture_output=True, text=True, timeout=8).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"rclone v(\d+)\.(\d+)\.(\d+)", out)
    if not m:
        return None
    return RcloneInfo(path, tuple(int(x) for x in m.groups()), out.splitlines()[0], origin)


def bundled_rclone_path() -> str | None:
    appdir = os.environ.get("APPDIR")
    cands = []
    if appdir:
        cands.append(Path(appdir) / "usr/lib/syncscope/rclone")
    cands.append(Path(__file__).resolve().parent.parent.parent / "vendor/rclone")
    for c in cands:
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)
    return None


def system_rclone_path() -> str | None:
    appdir = os.environ.get("APPDIR", "\0")
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = Path(d) / "rclone"
        if not str(p).startswith(appdir) and p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


def detect_rclone(choice: str = "auto") -> tuple[RcloneInfo | None, list[RcloneInfo]]:
    found: list[RcloneInfo] = []
    custom = os.environ.get("SYNCSCOPE_RCLONE")
    if custom:
        info = _probe(custom, "personalizado")
        return info, [info] if info else []
    if (p := system_rclone_path()) and (i := _probe(p, "sistema")):
        found.append(i)
    if (p := bundled_rclone_path()) and (i := _probe(p, "embutido")):
        found.append(i)
    if not found:
        return None, []
    if choice == "system":
        sel = next((f for f in found if f.origin == "sistema"), found[0])
    elif choice == "bundled":
        sel = next((f for f in found if f.origin == "embutido"), found[0])
    else:
        sel = max(found, key=lambda f: f.version)
    return sel, found


def clear_stale_locks() -> None:
    """Chamado só quando nenhum job está rodando: remove travas órfãs do bisync."""
    for f in BISYNC_WORKDIR.glob("*.lck"):
        try:
            f.unlink()
        except OSError:
            pass


def human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


# ---------------------------------------------------------------- jobs
@dataclass
class JobStats:
    bytes: int = 0
    total_bytes: int = 0
    speed: float = 0.0
    eta: int | None = None
    transfers: int = 0
    total_transfers: int = 0
    errors: int = 0
    current: list[tuple[str, int]] = field(default_factory=list)

    @property
    def percent(self) -> int:
        if self.total_bytes > 0:
            return min(100, int(self.bytes * 100 / self.total_bytes))
        if self.total_transfers > 0:
            return min(100, int(self.transfers * 100 / self.total_transfers))
        return 0


def _filters_file(pair: SyncPair) -> tuple[Path, str]:
    lines = []
    for pat in ALWAYS_EXCLUDE + [l.strip() for l in pair.excludes.splitlines()]:
        if not pat or pat.startswith("#"):
            continue
        if pat.endswith("/"):
            pat += "**"
        lines.append(f"- {pat}")
    content = "\n".join(lines) + "\n"
    path = FILTERS_DIR / f"{pair.id}.txt"
    if not path.exists() or path.read_text("utf-8") != content:
        path.write_text(content, "utf-8")
    return path, hashlib.md5(content.encode()).hexdigest()


def remote_spec(acc: Account, sub: str) -> str:
    return f"{acc.remote}:{sub.strip('/')}"


def build_command(rc: RcloneInfo, acc: Account, pair: SyncPair, st: Settings,
                  force_resync: bool = False) -> list[str]:
    ffile, fhash = _filters_file(pair)
    if pair.filters_hash and pair.filters_hash != fhash and pair.mode == "bi":
        pair.resync_needed = True
    pair.filters_hash = fhash
    local = pair.local_path
    remote = remote_spec(acc, pair.remote_path)
    common = ["--config", str(RCLONE_CONF), "--use-json-log", "-v",
              "--stats", "1s", "--stats-log-level", "NOTICE",
              "--transfers", str(max(1, st.transfers)), "--checkers", "8",
              "--retries", "3", "--low-level-retries", "10"]
    if st.bw_up or st.bw_down:
        common += ["--bwlimit", f"{st.bw_up or 'off'}:{st.bw_down or 'off'}"]
    if acc.kind == "drive":
        common += ["--fast-list"]
        if pair.mode in ("bi", "up", "mirror_up") or pair.gdocs == "skip":
            common += ["--drive-skip-gdocs"]

    m = pair.mode
    if m == "bi":
        cmd = ["bisync", local, remote, "--workdir", str(BISYNC_WORKDIR),
               "--filters-file", str(ffile), "--max-delete", str(st.max_delete_pct)]
        if rc.at_least(1, 66):
            cmd += ["--resilient", "--recover", "--max-lock", "5m",
                    "--conflict-resolve", "newer", "--conflict-loser", "num",
                    "--create-empty-src-dirs"]
        if pair.resync_needed or force_resync:
            cmd += ["--resync"]
            if rc.at_least(1, 64):
                cmd += ["--resync-mode", "newer"]
    elif m in ("up", "down"):
        src, dst = (local, remote) if m == "up" else (remote, local)
        cmd = ["copy", src, dst, "--filter-from", str(ffile), "--create-empty-src-dirs"]
    else:
        src, dst = (local, remote) if m == "mirror_up" else (remote, local)
        cmd = ["sync", src, dst, "--filter-from", str(ffile), "--create-empty-src-dirs"]
        if m == "mirror_down":
            trash = LOCAL_TRASH / pair.id / time.strftime("%Y-%m-%d_%H%M%S")
            cmd += ["--backup-dir", str(trash)]
    return [rc.path] + cmd + common


_FILE_MSG = [
    ("Copied (new)", "novo"),
    ("Copied (replaced existing)", "atualizado"),
    ("Copied (server-side copy)", "novo"),
    ("Moved", "movido"),
    ("Deleted", "removido"),
]


_TRANSLATE = [
    (r"directory not found", "pasta não encontrada"),
    (r"error reading source root directory", "erro ao ler a pasta de origem"),
    (r"error reading destination root directory", "erro ao ler a pasta de destino"),
    (r"couldn't fetch token|invalid_grant|token expired", "a autorização do Google expirou — reconecte a conta"),
    (r"no such host|dial tcp|connection refused|i/o timeout", "falha de conexão com a internet"),
    (r"quota exceeded|storageQuotaExceeded", "o espaço do Google Drive acabou"),
    (r"userRateLimitExceeded|rateLimitExceeded", "limite de requisições do Google; tentando mais devagar"),
    (r"permission denied", "permissão negada"),
    (r"no space left on device", "sem espaço no disco"),
    (r"Attempt (\d+)/(\d+) failed with (\d+) errors and:?\s*", ""),
]


def translate(msg: str) -> str:
    for pat, rep in _TRANSLATE:
        msg = re.sub(pat, rep, msg, flags=re.I)
    msg = msg.strip()
    return msg[:1].upper() + msg[1:]


class SyncJob(QObject):
    progress = Signal(str, object)              # pair_id, JobStats
    file_event = Signal(str, str, str, str)     # pair_id, tipo, nome, direção
    log_line = Signal(str, str, str)            # pair_id, nível, texto
    finished = Signal(str, bool, str)           # pair_id, ok, mensagem

    def __init__(self, rc: RcloneInfo, acc: Account, pair: SyncPair, st: Settings,
                 force_resync: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.rc, self.acc, self.pair, self.st = rc, acc, pair, st
        self.force_resync = force_resync
        self.stats = JobStats()
        self.errors: list[str] = []
        self.conflicts = 0
        self.needs_resync = False
        self.cancelled = False
        self.started_at = 0.0
        self._buf = b""
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("RCLONE_PASSWORD_COMMAND", "")
        self.proc.setProcessEnvironment(env)
        self.proc.readyReadStandardError.connect(self._read)
        self.proc.readyReadStandardOutput.connect(self._read_out)
        self.proc.finished.connect(self._done)
        self.proc.errorOccurred.connect(self._error)

    def start(self) -> None:
        Path(self.pair.local_path).mkdir(parents=True, exist_ok=True)
        cmd = build_command(self.rc, self.acc, self.pair, self.st, self.force_resync)
        self.resync_run = "--resync" in cmd
        self.log_line.emit(self.pair.id, "debug", " ".join(cmd[1:3]) + (" (ressincronização)" if self.resync_run else ""))
        self.started_at = time.time()
        self.proc.start(cmd[0], cmd[1:])

    def cancel(self) -> None:
        self.cancelled = True
        if self.proc.state() != QProcess.NotRunning:
            self.proc.terminate()
            QTimer.singleShot(4000, self._kill)

    def _kill(self) -> None:
        if self.proc.state() != QProcess.NotRunning:
            self.proc.kill()

    # -------------------------------------------------------------- parse
    def _read_out(self) -> None:
        self.proc.readAllStandardOutput()

    def _read(self) -> None:
        self._buf += bytes(self.proc.readAllStandardError())
        *lines, self._buf = self._buf.split(b"\n")
        for raw in lines:
            self._handle(raw.decode("utf-8", "replace").strip())

    def _handle(self, line: str) -> None:
        if not line:
            return
        try:
            j = json.loads(line)
        except ValueError:
            self._text(line, "info")
            return
        lvl = j.get("level", "info")
        msg = (j.get("msg") or "").strip()
        if "stats" in j:
            s = j["stats"]
            st = self.stats
            st.bytes = int(s.get("bytes", 0))
            st.total_bytes = int(s.get("totalBytes", 0))
            st.speed = float(s.get("speed", 0) or 0)
            st.eta = s.get("eta")
            st.transfers = int(s.get("transfers", 0))
            st.total_transfers = int(s.get("totalTransfers", 0))
            st.errors = int(s.get("errors", 0))
            st.current = [(t.get("name", ""), int(t.get("percentage", 0)))
                          for t in (s.get("transferring") or [])]
            self.progress.emit(self.pair.id, st)
            return
        obj = j.get("object") or ""
        otype = j.get("objectType") or ""
        for key, kind in _FILE_MSG:
            if key in msg and obj:
                direction = "down" if "local" in otype else "up"
                if self.pair.mode in ("up", "mirror_up"):
                    direction = "up"
                elif self.pair.mode in ("down", "mirror_down"):
                    direction = "down"
                if kind == "removido":
                    direction = "down" if "local" in otype else "up"
                self.file_event.emit(self.pair.id, kind, obj, direction)
                return
        self._text(msg, lvl)

    def _text(self, msg: str, lvl: str) -> None:
        low = msg.lower()
        if "experimental" in low:
            return
        m = re.search(r"attempt (\d+)/(\d+) failed", low)
        if m and m.group(1) != m.group(2):
            return
        msg = translate(msg)
        low = msg.lower()
        if "--resync" in msg and ("must run" in low or "cannot find prior" in low or "aborted" in low):
            self.needs_resync = True
        if "changed in both paths" in low:
            self.conflicts += 1
            self.file_event.emit(self.pair.id, "conflito", msg.split(" - ")[-1].strip(), "")
            return
        if "max-delete" in low or "too many deletes" in low or "excessive deletes" in low:
            self.errors.append("Trava de segurança: muitas exclusões de uma vez. "
                               "Confira as pastas e use 'Ressincronizar' se estiver correto.")
        if lvl in ("error", "critical"):
            clean = re.sub(r"^\S+\s+:\s*", "", msg)
            self.errors.append(clean)
        if lvl in ("error", "critical", "warning", "notice"):
            self.log_line.emit(self.pair.id, lvl, msg)

    def _error(self, err) -> None:
        if err == QProcess.FailedToStart:
            self.errors.append("Não foi possível iniciar o rclone.")
            self.finished.emit(self.pair.id, False, self.errors[-1])

    def _done(self, code: int, _status) -> None:
        if self._buf:
            self._handle(self._buf.decode("utf-8", "replace"))
            self._buf = b""
        if self.cancelled:
            self.finished.emit(self.pair.id, False, "Pausado")
            return
        ok = code == 0
        if ok:
            msg = "Sincronizado"
            if self.conflicts:
                msg = f"Sincronizado com {self.conflicts} conflito(s)"
        else:
            msg = self.errors[-1] if self.errors else f"rclone terminou com código {code}"
        self.finished.emit(self.pair.id, ok, msg)


# ---------------------------------------------------------- utilitários
class RcloneCall(QObject):
    """Executa um comando curto do rclone e devolve stdout/stderr."""
    done = Signal(int, str, str)

    def __init__(self, rc: RcloneInfo, args: list[str], parent=None) -> None:
        super().__init__(parent)
        self.proc = QProcess(self)
        self.proc.finished.connect(self._fin)
        self.proc.errorOccurred.connect(self._err)
        self.args = args + ["--config", str(RCLONE_CONF)]
        self.rc = rc
        self.out = ""

    def start(self) -> "RcloneCall":
        self.proc.start(self.rc.path, self.args)
        return self

    def _fin(self, code, _s) -> None:
        out = bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")
        err = bytes(self.proc.readAllStandardError()).decode("utf-8", "replace")
        self.done.emit(code, out, err)

    def _err(self, e) -> None:
        if e == QProcess.FailedToStart:
            self.done.emit(-1, "", "rclone não encontrado")


def read_rclone_conf() -> dict[str, dict[str, str]]:
    import configparser
    cp = configparser.RawConfigParser()
    try:
        cp.read(RCLONE_CONF, encoding="utf-8")
    except configparser.Error:
        return {}
    return {s: dict(cp.items(s)) for s in cp.sections()}


def remove_remote(name: str) -> None:
    import configparser
    cp = configparser.RawConfigParser()
    cp.read(RCLONE_CONF, encoding="utf-8")
    if cp.has_section(name):
        cp.remove_section(name)
        with open(RCLONE_CONF, "w", encoding="utf-8") as fh:
            cp.write(fh)


def fetch_google_identity(remote: str) -> tuple[str, str]:
    """Lê e-mail/nome da conta usando o token salvo pelo rclone (logo após conectar)."""
    import urllib.request
    conf = read_rclone_conf().get(remote, {})
    try:
        token = json.loads(conf.get("token", "{}")).get("access_token")
    except ValueError:
        token = None
    if not token:
        return "", ""
    req = urllib.request.Request(
        "https://www.googleapis.com/drive/v3/about?fields=user(emailAddress,displayName)",
        headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            u = json.load(r).get("user", {})
            return u.get("emailAddress", ""), u.get("displayName", "")
    except Exception:
        return "", ""


def free_remote_name(prefix: str = "gdrive") -> str:
    names = set(read_rclone_conf())
    i = 1
    while f"{prefix}{i}" in names:
        i += 1
    return f"{prefix}{i}"


def which(name: str) -> str | None:
    return shutil.which(name)
