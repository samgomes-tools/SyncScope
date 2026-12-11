"""Agendador: fila de sincronizações, intervalos, eventos locais e novas tentativas."""
from __future__ import annotations

import time

import os

from PySide6.QtCore import QObject, QTimer, Signal

from .config import Config, SyncPair
from .engine import RcloneInfo, SyncJob, JobStats, clear_stale_locks
from .watcher import FolderWatcher


class SyncManager(QObject):
    pair_state = Signal(str)                  # pair_id (estado mudou)
    pair_progress = Signal(str, object)       # pair_id, JobStats
    activity = Signal(str, str, str, str)     # pair_id, tipo, nome, direção
    log = Signal(str, str, str)               # pair_id, nível, texto
    overall = Signal()
    notify = Signal(str, str, bool)           # título, texto, erro?

    def __init__(self, cfg: Config, rc: RcloneInfo | None) -> None:
        super().__init__()
        self.cfg, self.rc = cfg, rc
        self.queue: list[str] = []
        self.running: dict[str, SyncJob] = {}
        self.force: set[str] = set()
        self.changed_during: set[str] = set()
        self.suppress_until: dict[str, float] = {}
        self.local_writes: dict[str, int] = {}
        self.retry_count: dict[str, int] = {}
        self.errors: dict[str, list[str]] = {}
        self._debounce: dict[str, QTimer] = {}
        self.last_attempt: dict[str, float] = {}
        self.watcher = FolderWatcher()
        self.watcher.changed.connect(self._local_change)
        self.tick = QTimer(self)
        self.tick.setInterval(20_000)
        self.tick.timeout.connect(self._check_due)
        self.tick.start()
        clear_stale_locks()
        self.refresh_watches()

    # ------------------------------------------------------------ estado
    def set_rclone(self, rc: RcloneInfo | None) -> None:
        self.rc = rc

    def is_running(self, pid: str) -> bool:
        return pid in self.running

    def is_queued(self, pid: str) -> bool:
        return pid in self.queue

    def stats(self, pid: str) -> JobStats | None:
        j = self.running.get(pid)
        return j.stats if j else None

    def total_speed(self) -> float:
        return sum(j.stats.speed for j in self.running.values())

    def refresh_watches(self) -> None:
        roots = {p.id: p.local_path for p in self.cfg.pairs
                 if p.enabled and p.watch and p.mode not in ("down", "mirror_down")}
        self.watcher.set_pairs(roots)

    # ------------------------------------------------------------- fila
    def enqueue(self, pid: str, force_resync: bool = False, manual: bool = False) -> None:
        p = self.cfg.pair(pid)
        if not p or (not p.enabled and not manual):
            return
        if self.cfg.settings.paused and not manual:
            return
        if force_resync:
            self.force.add(pid)
        if pid in self.running:
            self.changed_during.add(pid)
            return
        if pid not in self.queue:
            self.queue.append(pid)
        self.pair_state.emit(pid)
        QTimer.singleShot(0, self._pump)

    def sync_all(self, manual: bool = True) -> None:
        for p in self.cfg.pairs:
            if p.enabled:
                self.enqueue(p.id, manual=manual)

    def cancel(self, pid: str) -> None:
        if pid in self.queue:
            self.queue.remove(pid)
            self.pair_state.emit(pid)
        if pid in self.running:
            self.running[pid].cancel()

    def pause_all(self, paused: bool) -> None:
        self.cfg.settings.paused = paused
        self.cfg.save()
        if paused:
            for pid in list(self.queue):
                self.queue.remove(pid)
                self.pair_state.emit(pid)
            for j in list(self.running.values()):
                j.cancel()
        else:
            self.sync_all(manual=False)
        self.overall.emit()

    def remove_pair(self, pid: str) -> None:
        self.cancel(pid)
        self.cfg.pairs = [p for p in self.cfg.pairs if p.id != pid]
        self.cfg.save()
        self.refresh_watches()

    def _pump(self) -> None:
        if not self.rc:
            return
        while self.queue and len(self.running) < max(1, self.cfg.settings.max_parallel):
            pid = self.queue.pop(0)
            p = self.cfg.pair(pid)
            acc = self.cfg.account(p.account_id) if p else None
            if not p or not acc:
                continue
            if p.source == "disk" and not os.path.ismount(p.local_path):
                # disco removível desconectado: não escreve no ponto de montagem vazio
                p.last_result = "erro"
                p.last_message = f"Disco não conectado ({p.local_path}). Conecte-o para sincronizar."
                self.pair_state.emit(pid)
                continue
            job = SyncJob(self.rc, acc, p, self.cfg.settings, force_resync=pid in self.force, parent=self)
            self.force.discard(pid)
            self.local_writes[pid] = 0
            self.errors[pid] = []
            job.progress.connect(self.pair_progress)
            job.file_event.connect(self._file_event)
            job.log_line.connect(self._log)
            job.finished.connect(self._finished)
            self.running[pid] = job
            job.start()
            self.pair_state.emit(pid)
        self.overall.emit()

    # ----------------------------------------------------------- eventos
    def _file_event(self, pid, kind, name, direction) -> None:
        if direction == "down":
            self.local_writes[pid] = self.local_writes.get(pid, 0) + 1
        self.activity.emit(pid, kind, name, direction)

    def _log(self, pid, lvl, text) -> None:
        if lvl in ("error", "critical"):
            self.errors.setdefault(pid, []).append(text)
        self.log.emit(pid, lvl, text)

    def _finished(self, pid: str, ok: bool, msg: str) -> None:
        job = self.running.pop(pid, None)
        self.last_attempt[pid] = time.time()
        p = self.cfg.pair(pid)
        if p and job:
            if ok:
                p.last_sync = time.time()
                p.last_result = "conflito" if job.conflicts else "ok"
                if job.resync_run:
                    p.resync_needed = False
                self.retry_count.pop(pid, None)
            elif msg == "Pausado":
                p.last_result = "pausado"
            else:
                p.last_result = "erro"
                if job.needs_resync and not job.resync_run and self.retry_count.get(pid, 0) < 1:
                    # bisync perdeu o histórico (ex.: interrompido): refaz a base com segurança
                    self.retry_count[pid] = 1
                    self.log.emit(pid, "notice", "Refazendo a base de comparação (--resync)…")
                    self.force.add(pid)
                    self.queue.insert(0, pid)
                elif self.cfg.settings.notify:
                    self.notify.emit(f"Erro em {p.name}", msg, True)
            p.last_message = msg
            if job.conflicts and self.cfg.settings.notify:
                self.notify.emit(f"Conflitos em {p.name}",
                                 f"{job.conflicts} arquivo(s) alterado(s) nos dois lados. "
                                 "As duas versões foram mantidas.", False)
            self.cfg.save()
            wrote = self.local_writes.get(pid, 0)
            if wrote:
                self.suppress_until[pid] = time.time() + 2.0
            if pid in self.changed_during:
                self.changed_during.discard(pid)
                if not wrote and ok:
                    self.enqueue(pid)
        self.pair_state.emit(pid)
        if not self.running:
            clear_stale_locks()
        self._pump()

    def _local_change(self, pid: str) -> None:
        if time.time() < self.suppress_until.get(pid, 0):
            return
        if pid in self.running:
            self.changed_during.add(pid)
            return
        t = self._debounce.get(pid)
        if not t:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(lambda pid=pid: self.enqueue(pid))
            self._debounce[pid] = t
        t.start(4000)

    def _check_due(self) -> None:
        if self.cfg.settings.paused:
            return
        now = time.time()
        for p in self.cfg.pairs:
            if not p.enabled or p.interval_min <= 0:
                continue
            if p.id in self.running or p.id in self.queue:
                continue
            if now - p.last_sync >= p.interval_min * 60:
                if p.last_result == "erro" and now - self.last_attempt.get(p.id, 0) < 120:
                    continue
                self.enqueue(p.id)

    def shutdown(self) -> None:
        self.watcher.stop()
        for j in list(self.running.values()):
            j.cancel()
            j.proc.waitForFinished(5000)
