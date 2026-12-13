"""Configuração persistente do SyncScope (contas, pastas e preferências)."""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path

APP_NAME = "SyncScope"
APP_VERSION = "1.3.0"
APP_ID = "syncscope"


def _xdg(var: str, fallback: str) -> Path:
    return Path(os.environ.get(var) or (Path.home() / fallback))


CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config") / APP_ID
DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share") / APP_ID
CONFIG_FILE = CONFIG_DIR / "config.json"
RCLONE_CONF = CONFIG_DIR / "rclone.conf"
BISYNC_WORKDIR = DATA_DIR / "bisync"
FILTERS_DIR = CONFIG_DIR / "filtros"
LOCAL_TRASH = DATA_DIR / "lixeira"
LOG_FILE = DATA_DIR / "atividade.log"

MODES = {
    "bi": "Bidirecional",
    "up": "Somente enviar",
    "down": "Somente baixar",
    "mirror_up": "Espelho para o Drive",
    "mirror_down": "Espelho do Drive",
}

MODE_HELP = {
    "bi": "Alterações nos dois lados são aplicadas no outro, como no Insync.",
    "up": "Envia arquivos novos e alterados. Nada é apagado no Drive.",
    "down": "Baixa arquivos novos e alterados. Nada é apagado no computador.",
    "mirror_up": "O Drive fica idêntico à pasta local (apagados vão para a lixeira do Drive).",
    "mirror_down": "A pasta local fica idêntica ao Drive (apagados vão para a lixeira do SyncScope).",
}


@dataclass
class Account:
    id: str
    label: str
    remote: str              # nome do remoto no rclone.conf
    kind: str = "drive"      # drive | local (usado em testes)
    email: str = ""

    @staticmethod
    def new(label: str, remote: str, kind: str = "drive") -> "Account":
        return Account(id=uuid.uuid4().hex[:8], label=label, remote=remote, kind=kind)


@dataclass
class SyncPair:
    id: str
    account_id: str
    local_path: str
    remote_path: str          # caminho dentro do Drive ("" = raiz)
    remote_id: str = ""       # ID da pasta no Drive (para abrir no navegador)
    mode: str = "bi"
    source: str = "folder"    # folder | disk (disco/partição inteira)
    enabled: bool = True
    watch: bool = True        # sincronizar ao detectar alterações locais
    interval_min: int = 5     # verificar o Drive a cada N minutos (0 = manual)
    excludes: str = ".git/\nnode_modules/\n*.tmp\n*.part\n~$*\n.~lock.*#\n"
    gdocs: str = "skip"       # skip | export
    resync_needed: bool = True
    filters_hash: str = ""
    last_sync: float = 0.0
    last_result: str = ""     # ok | erro | conflito
    last_message: str = ""

    @staticmethod
    def new(account_id: str, local_path: str, remote_path: str, mode: str = "bi") -> "SyncPair":
        return SyncPair(id=uuid.uuid4().hex[:8], account_id=account_id,
                        local_path=local_path, remote_path=remote_path, mode=mode)

    @property
    def name(self) -> str:
        return Path(self.local_path).name or self.local_path


@dataclass
class Settings:
    start_minimized: bool = False
    autostart: bool = False
    close_to_tray: bool = True
    minimize_to_tray: bool = True
    theme: str = "auto"       # auto (segue o Plasma) | light | dark
    check_updates: bool = True        # procurar versões novas no GitHub
    skipped_version: str = ""         # versão que o usuário mandou ignorar
    notify: bool = True
    max_parallel: int = 2
    transfers: int = 4
    bw_up: str = ""           # ex.: 2M  (vazio = sem limite)
    bw_down: str = ""
    max_delete_pct: int = 50  # trava de segurança do modo bidirecional
    paused: bool = False
    rclone_choice: str = "auto"   # auto | system | bundled


@dataclass
class Config:
    accounts: list[Account] = field(default_factory=list)
    pairs: list[SyncPair] = field(default_factory=list)
    settings: Settings = field(default_factory=Settings)

    # ------------------------------------------------------------------
    @classmethod
    def load(cls) -> "Config":
        for d in (CONFIG_DIR, DATA_DIR, BISYNC_WORKDIR, FILTERS_DIR):
            d.mkdir(parents=True, exist_ok=True)
        if RCLONE_CONF.exists():
            os.chmod(RCLONE_CONF, 0o600)
        try:
            raw = json.loads(CONFIG_FILE.read_text("utf-8"))
        except (OSError, ValueError):
            return cls()
        cfg = cls()
        for a in raw.get("accounts", []):
            cfg.accounts.append(Account(**{k: v for k, v in a.items() if k in Account.__dataclass_fields__}))
        for p in raw.get("pairs", []):
            cfg.pairs.append(SyncPair(**{k: v for k, v in p.items() if k in SyncPair.__dataclass_fields__}))
        s = raw.get("settings", {})
        cfg.settings = Settings(**{k: v for k, v in s.items() if k in Settings.__dataclass_fields__})
        return cfg

    def save(self) -> None:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        data = {
            "accounts": [asdict(a) for a in self.accounts],
            "pairs": [asdict(p) for p in self.pairs],
            "settings": asdict(self.settings),
        }
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
        os.replace(tmp, CONFIG_FILE)

    def account(self, acc_id: str) -> Account | None:
        return next((a for a in self.accounts if a.id == acc_id), None)

    def pair(self, pair_id: str) -> SyncPair | None:
        return next((p for p in self.pairs if p.id == pair_id), None)


# exclusões extras sugeridas ao sincronizar um disco inteiro
DISK_EXCLUDES = "lost+found/\n.Trash-*/\n$RECYCLE.BIN/\nSystem Volume Information/\n.snapshots/\n"
