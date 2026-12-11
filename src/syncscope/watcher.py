"""Monitor de alterações locais via inotify (ctypes, sem dependências).

Uma única thread observa todas as pastas sincronizadas. Cada evento é
convertido em `changed(pair_id)`; o debounce é feito na interface.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import select
import struct
import threading

from PySide6.QtCore import QObject, Signal

IN_MODIFY = 0x002
IN_ATTRIB = 0x004
IN_CLOSE_WRITE = 0x008
IN_MOVED_FROM = 0x040
IN_MOVED_TO = 0x080
IN_CREATE = 0x100
IN_DELETE = 0x200
IN_DELETE_SELF = 0x400
IN_MOVE_SELF = 0x800
IN_IGNORED = 0x8000
IN_ISDIR = 0x40000000
IN_ONLYDIR = 0x01000000
IN_NONBLOCK = 0o4000
IN_CLOEXEC = 0o2000000

MASK = (IN_CLOSE_WRITE | IN_MOVED_FROM | IN_MOVED_TO | IN_CREATE |
        IN_DELETE | IN_DELETE_SELF | IN_MOVE_SELF | IN_ATTRIB)
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".cache"}
EVENT_HDR = struct.Struct("iIII")


class _Inotify:
    def __init__(self) -> None:
        libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
        self._add = libc.inotify_add_watch
        self._add.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        self._rm = libc.inotify_rm_watch
        self._rm.argtypes = [ctypes.c_int, ctypes.c_int]
        self.fd = libc.inotify_init1(IN_NONBLOCK | IN_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1 falhou")

    def add(self, path: str) -> int:
        wd = self._add(self.fd, os.fsencode(path), MASK | IN_ONLYDIR)
        if wd < 0:
            err = ctypes.get_errno()
            raise OSError(err, os.strerror(err))
        return wd

    def rm(self, wd: int) -> None:
        self._rm(self.fd, wd)


class FolderWatcher(QObject):
    changed = Signal(str)          # pair_id
    limit_reached = Signal(str)    # mensagem de aviso

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._wd: dict[int, tuple[str, str]] = {}     # wd -> (pair_id, caminho)
        self._roots: dict[str, str] = {}               # pair_id -> raiz
        self._muted: set[str] = set()
        self._warned = False
        try:
            self._ino = _Inotify()
        except OSError:
            self._ino = None
            return
        self._stop_r, self._stop_w = os.pipe()
        self._thread = threading.Thread(target=self._loop, name="inotify", daemon=True)
        self._thread.start()

    @property
    def available(self) -> bool:
        return self._ino is not None

    @property
    def watch_count(self) -> int:
        return len(self._wd)

    # -------------------------------------------------------------- API
    def set_pairs(self, roots: dict[str, str]) -> None:
        """roots: pair_id -> pasta local. Recria apenas o que mudou."""
        if not self._ino:
            return
        with self._lock:
            for pid in [p for p in self._roots if self._roots[p] != roots.get(p)]:
                self._drop(pid)
            new = {p: r for p, r in roots.items() if p not in self._roots}
        for pid, root in new.items():
            threading.Thread(target=self._add_tree, args=(pid, root), daemon=True).start()

    def mute(self, pair_id: str, muted: bool) -> None:
        """Ignora eventos de uma pasta (durante a própria sincronização)."""
        with self._lock:
            (self._muted.add if muted else self._muted.discard)(pair_id)

    # ---------------------------------------------------------- interno
    def _drop(self, pid: str) -> None:
        for wd in [w for w, (p, _) in self._wd.items() if p == pid]:
            self._ino.rm(wd)
            self._wd.pop(wd, None)
        self._roots.pop(pid, None)

    def _add_tree(self, pid: str, root: str) -> None:
        with self._lock:
            self._roots[pid] = root
        for dirpath, dirnames, _ in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            if not self._add_one(pid, dirpath):
                return

    def _add_one(self, pid: str, path: str) -> bool:
        try:
            wd = self._ino.add(path)
        except OSError as e:
            if e.errno == 28 and not self._warned:     # ENOSPC: limite de watches
                self._warned = True
                self.limit_reached.emit(
                    "O limite do sistema para monitorar pastas foi atingido. "
                    "Aumente-o na aba Diagnóstico para detectar todas as alterações.")
                return False
            return True
        with self._lock:
            if self._roots.get(pid) is None:
                self._ino.rm(wd)
                return False
            self._wd[wd] = (pid, path)
        return True

    def _loop(self) -> None:
        fd = self._ino.fd
        while True:
            r, _, _ = select.select([fd, self._stop_r], [], [])
            if self._stop_r in r:
                return
            try:
                buf = os.read(fd, 64 * 1024)
            except BlockingIOError:
                continue
            fired: set[str] = set()
            i = 0
            while i + EVENT_HDR.size <= len(buf):
                wd, mask, _cookie, ln = EVENT_HDR.unpack_from(buf, i)
                name = buf[i + EVENT_HDR.size:i + EVENT_HDR.size + ln].rstrip(b"\0")
                i += EVENT_HDR.size + ln
                with self._lock:
                    info = self._wd.get(wd)
                    if mask & IN_IGNORED:
                        self._wd.pop(wd, None)
                if not info:
                    continue
                pid, path = info
                if mask & IN_ISDIR and mask & (IN_CREATE | IN_MOVED_TO):
                    sub = os.path.join(path, os.fsdecode(name))
                    if os.path.basename(sub) not in SKIP_DIRS:
                        threading.Thread(target=self._add_subtree, args=(pid, sub), daemon=True).start()
                fname = os.fsdecode(name)
                if fname.endswith((".partial", ".part")) or fname.startswith(".~tmp~"):
                    continue
                with self._lock:
                    if pid in self._muted:
                        continue
                fired.add(pid)
            for pid in fired:
                self.changed.emit(pid)

    def _add_subtree(self, pid: str, root: str) -> None:
        for dirpath, dirnames, _ in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            if not self._add_one(pid, dirpath):
                return

    def stop(self) -> None:
        if self._ino:
            os.write(self._stop_w, b"x")
