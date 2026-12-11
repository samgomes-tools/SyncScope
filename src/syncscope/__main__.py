"""Ponto de entrada do SyncScope."""
from __future__ import annotations

import os
import sys


def main() -> int:
    # Wayland quando disponível, X11 como reserva
    if "QT_QPA_PLATFORM" not in os.environ and os.environ.get("WAYLAND_DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "wayland;xcb"

    from PySide6.QtCore import Qt
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtWidgets import QApplication

    from .config import Config, DATA_DIR, APP_NAME
    from .theme import apply_theme, app_icon

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("syncscope")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(app_icon())

    # instância única: um segundo clique só traz a janela para frente
    key = f"syncscope-{os.getuid()}"
    sock = QLocalSocket()
    sock.connectToServer(key)
    if sock.waitForConnected(300):
        sock.write(b"show")
        sock.waitForBytesWritten(300)
        return 0
    QLocalServer.removeServer(key)
    server = QLocalServer()
    server.listen(key)

    cfg = Config.load()
    apply_theme(app, DATA_DIR, cfg.settings.theme)

    from .ui import MainWindow
    from . import system
    win = MainWindow(cfg)

    def on_conn():
        c = server.nextPendingConnection()
        c.readyRead.connect(win.show_window)
    server.newConnection.connect(on_conn)

    if cfg.settings.autostart:
        system.set_autostart(True)      # atualiza o caminho caso o AppImage tenha sido movido
    minimized = "--minimized" in sys.argv or cfg.settings.start_minimized
    if not minimized:
        win.show()
    elif not win.tray.isVisible():
        # no login o painel do Plasma pode ainda não ter criado a bandeja: espera até 20 s
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QSystemTrayIcon
        tries = {"n": 0}

        def wait_tray():
            if QSystemTrayIcon.isSystemTrayAvailable():
                win.tray.show()
                return
            tries["n"] += 1
            if tries["n"] >= 20:
                win.show()          # sem bandeja: mostra a janela para não "sumir"
            else:
                QTimer.singleShot(1000, wait_tray)
        wait_tray()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
