"""Detecção da distro, dependências e integração com o sistema."""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Distro:
    id: str
    name: str
    family: str        # debian | fedora | arch | suse | outro
    pkg: str           # apt | dnf | pacman | zypper | ""


def detect_distro() -> Distro:
    info: dict[str, str] = {}
    for f in ("/etc/os-release", "/usr/lib/os-release"):
        try:
            for line in Path(f).read_text().splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    info[k] = v.strip().strip('"')
            break
        except OSError:
            continue
    did = info.get("ID", "linux")
    like = f"{did} {info.get('ID_LIKE', '')}".lower()
    name = info.get("PRETTY_NAME", did)
    if any(x in like for x in ("arch", "manjaro", "endeavour", "cachyos")):
        return Distro(did, name, "arch", "pacman")
    if any(x in like for x in ("fedora", "rhel", "centos", "nobara")):
        return Distro(did, name, "fedora", "dnf")
    if any(x in like for x in ("debian", "ubuntu", "mint", "pop", "elementary", "zorin")):
        return Distro(did, name, "debian", "apt")
    if "suse" in like:
        return Distro(did, name, "suse", "zypper")
    return Distro(did, name, "outro", "")


# nome lógico -> pacote por família
PACKAGES = {
    "rclone": {"debian": "rclone", "fedora": "rclone", "arch": "rclone", "suse": "rclone"},
    "fuse": {"debian": "libfuse2t64 | libfuse2", "fedora": "fuse-libs", "arch": "fuse2", "suse": "libfuse2"},
    "xcb-cursor": {"debian": "libxcb-cursor0", "fedora": "xcb-util-cursor", "arch": "xcb-util-cursor",
                   "suse": "libxcb-cursor0"},
    "xdg-open": {"debian": "xdg-utils", "fedora": "xdg-utils", "arch": "xdg-utils", "suse": "xdg-utils"},
}


def _lib_present(*names: str) -> bool:
    dirs = ["/usr/lib", "/usr/lib64", "/lib", "/lib64", "/usr/lib/x86_64-linux-gnu",
            "/lib/x86_64-linux-gnu", "/usr/lib/aarch64-linux-gnu"]
    appdir = os.environ.get("APPDIR")
    if appdir:
        dirs.insert(0, f"{appdir}/usr/lib")
    return any(Path(d, n).exists() for d in dirs for n in names)


def check_dependencies() -> list[tuple[str, str, bool, str]]:
    """(chave, descrição, ok, detalhe)"""
    res = []
    res.append(("fuse", "FUSE 2 (para abrir AppImages)", _lib_present("libfuse.so.2"),
                "Sem ele o AppImage precisa ser aberto com --appimage-extract-and-run."))
    res.append(("xcb-cursor", "libxcb-cursor (interface Qt no X11)",
                _lib_present("libxcb-cursor.so.0"), "Necessária para a janela abrir em sessões X11."))
    res.append(("xdg-open", "xdg-open (abrir navegador para login)", bool(shutil.which("xdg-open")),
                "Usado para abrir a página de login do Google e as pastas."))
    lim = inotify_limit()
    res.append(("inotify", "Limite de pastas monitoradas", lim >= 65536,
                f"Atual: {lim:,}".replace(",", ".") + " (recomendado: 524.288 para pastas grandes)."))
    return res


def install_command(distro: Distro, keys: list[str]) -> list[str] | None:
    pk = []
    for k in keys:
        p = PACKAGES.get(k, {}).get(distro.family)
        if p:
            pk.append(p)
    if not pk or not distro.pkg:
        return None
    if distro.pkg == "apt":
        # escolhe entre alternativas (ex.: libfuse2t64 | libfuse2)
        names = " ".join(
            f"$(apt-cache show {p.split(' | ')[0]} >/dev/null 2>&1 && echo {p.split(' | ')[0]} || echo {p.split(' | ')[-1]})"
            if " | " in p else p for p in pk)
        script = f"apt-get update && apt-get install -y {names}"
    elif distro.pkg == "dnf":
        script = "dnf install -y " + " ".join(pk)
    elif distro.pkg == "pacman":
        script = "pacman -S --needed --noconfirm " + " ".join(pk)
    else:
        script = "zypper --non-interactive install " + " ".join(pk)
    return ["pkexec", "sh", "-c", script]


def inotify_limit() -> int:
    try:
        return int(Path("/proc/sys/fs/inotify/max_user_watches").read_text().strip())
    except (OSError, ValueError):
        return 0


def raise_inotify_command(value: int = 524288) -> list[str]:
    script = (f"echo fs.inotify.max_user_watches={value} > /etc/sysctl.d/90-syncscope.conf && "
              f"sysctl -w fs.inotify.max_user_watches={value}")
    return ["pkexec", "sh", "-c", script]


# ------------------------------------------------------------- autostart
AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart/syncscope.desktop"


def exec_path() -> str:
    return os.environ.get("APPIMAGE") or shutil.which("syncscope") or "syncscope"


def autostart_enabled() -> bool:
    return AUTOSTART.exists()


def set_autostart(enabled: bool) -> None:
    if not enabled:
        AUTOSTART.unlink(missing_ok=True)
        return
    AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    AUTOSTART.write_text(
        "[Desktop Entry]\nType=Application\nName=SyncScope\n"
        f"Exec=\"{exec_path()}\" --minimized\nIcon=syncscope\n"
        "X-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=10\n"
        "X-KDE-autostart-after=panel\n"
        "Comment=Sincronização de pastas com o Google Drive\n", "utf-8")


def open_path(target: str) -> None:
    import subprocess
    try:
        subprocess.Popen(["xdg-open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env=clean_env())
    except OSError:
        pass


def clean_env() -> dict[str, str]:
    """Ambiente sem as variáveis do AppImage, para abrir programas do sistema."""
    env = dict(os.environ)
    for k in ("LD_LIBRARY_PATH", "PYTHONHOME", "PYTHONPATH", "QT_PLUGIN_PATH",
              "QT_QPA_PLATFORM_PLUGIN_PATH"):
        orig = env.pop(f"SYNCSCOPE_ORIG_{k}", None)
        if orig:
            env[k] = orig
        else:
            env.pop(k, None)
    return env


# ------------------------------------------------------------- discos
@dataclass
class Volume:
    name: str          # rótulo do disco (ou nome do ponto de montagem)
    path: str          # ponto de montagem
    fs: str            # tipo de sistema de arquivos
    total: int
    free: int
    removable: bool = False
    system: bool = False   # disco do sistema (/)
    device: str = ""


_SKIP_FS = {"tmpfs", "devtmpfs", "squashfs", "overlay", "proc", "sysfs", "efivarfs", "ramfs", "cgroup",
            "cgroup2", "autofs", "devpts", "mqueue", "debugfs", "tracefs", "securityfs", "pstore",
            "bpf", "configfs", "fusectl", "hugetlbfs", "binfmt_misc", "nsfs", "fuse.portal",
            "fuse.gvfsd-fuse", "fuse.appimage", "iso9660", "udf", "nfsd", "rpc_pipefs"}
_SKIP_PREFIX = ("/snap", "/boot", "/var/lib/docker", "/var/lib/containers", "/run/user", "/proc", "/sys",
                "/dev", "/tmp", "/var/snap", "/efi", "/recovery")


def _is_removable(device: str, path: str) -> bool:
    if path.startswith(("/media/", "/run/media/", "/mnt/usb")):
        return True
    name = os.path.basename(device)
    while name and name[-1].isdigit():
        name = name[:-1]
    if name.startswith("nvme") and "p" in name:
        name = name.rsplit("p", 1)[0]
    try:
        return Path(f"/sys/block/{name}/removable").read_text().strip() == "1"
    except OSError:
        return False


def list_volumes() -> list[Volume]:
    """Discos e partições montados que podem ser sincronizados (com escrita)."""
    from PySide6.QtCore import QStorageInfo
    out: list[Volume] = []
    seen: set[str] = set()
    for st in QStorageInfo.mountedVolumes():
        if not (st.isValid() and st.isReady()) or st.isReadOnly():
            continue
        fs = bytes(st.fileSystemType()).decode(errors="replace")
        path = st.rootPath()
        dev = bytes(st.device()).decode(errors="replace")
        if fs in _SKIP_FS or (path != "/" and path.startswith(_SKIP_PREFIX)):
            continue
        if not dev.startswith("/dev/") and fs not in ("fuseblk", "ntfs3", "exfat", "vfat", "zfs"):
            continue
        if dev in seen and path != "/":      # subvolumes btrfs do mesmo disco: fica o primeiro
            continue
        seen.add(dev)
        label = st.name() or ("Sistema" if path == "/" else ("Pasta pessoal" if path == str(Path.home())
                                                             else os.path.basename(path) or path))
        out.append(Volume(label, path, fs, st.bytesTotal(), st.bytesAvailable(),
                          _is_removable(dev, path), path == "/", dev))
    out.sort(key=lambda v: (not v.system, v.removable, v.name.lower()))
    return out


def volume_for(path: str) -> Volume | None:
    for v in list_volumes():
        if v.path == path:
            return v
    return None
