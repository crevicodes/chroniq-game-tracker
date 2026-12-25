"""Starts the program: one copy at a time, with a tray icon."""

import ctypes
import logging
import sys

from PySide6.QtGui import QAction
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from chroniq.database import default_path
from chroniq.ui import theme
from chroniq.ui.state import State
from chroniq.ui.window import MainWindow

CHANNEL = "ChroniqWindow"  # how a second copy tells the first to show itself

log = logging.getLogger(__name__)


def open_app(hidden: bool = False) -> int:
    if sys.platform != "win32":
        print("Chroniq needs Windows.")
        return 1
    from chroniq import steam, windows
    from chroniq.recorder import Recorder

    # Gives Chroniq its own taskbar icon instead of Python's.
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Chroniq")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("ChronIQ")
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)
    theme.load_fonts()

    if _show_running_copy():
        return 0
    if windows.already_running():
        QMessageBox.information(
            None,
            "ChronIQ",
            "Chroniq is already recording in a terminal. Press Ctrl+C there, then open this again.",
        )
        return 1

    path = default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=path.with_name("chroniq.log"), format="%(asctime)s %(levelname)s %(message)s"
    )
    # There is no console to print errors to, so write them to the log.
    sys.excepthook = lambda *error: log.error("Unexpected error", exc_info=error)

    recorder = Recorder(path)
    steam_folder = steam.find_folder()
    state = State(path, recorder, steam.Steam(steam_folder) if steam_folder else None)
    recorder.start()
    window = MainWindow(state)
    tray = Tray(app, window, state)
    server = QLocalServer()
    QLocalServer.removeServer(CHANNEL)
    server.newConnection.connect(tray.show_window)
    server.listen(CHANNEL)
    if not hidden:
        window.show()
    try:
        return app.exec()
    finally:
        recorder.finish()
        state.database.close()


def _show_running_copy() -> bool:
    socket = QLocalSocket()
    socket.connectToServer(CHANNEL)
    return socket.waitForConnected(500)


class Tray(QSystemTrayIcon):
    def __init__(self, app: QApplication, window: MainWindow, state: State):
        super().__init__(app.windowIcon())
        self.app, self.window, self.state = app, window, state
        self.explained = state.database.setting("explained_tray", False)
        self.setToolTip("ChronIQ")

        self.menu = QMenu()
        show, self.pause, leave = QAction("Open ChronIQ"), QAction("Pause"), QAction("Quit")
        show.triggered.connect(self.show_window)
        self.pause.triggered.connect(window.toggle_pause)
        leave.triggered.connect(app.quit)
        self.actions = [show, self.pause, leave]  # keeps them from being deleted
        self.menu.addActions(self.actions)
        self.menu.aboutToShow.connect(
            lambda: self.pause.setText("Resume" if state.recorder.paused.is_set() else "Pause")
        )
        self.setContextMenu(self.menu)
        self.activated.connect(self._clicked)
        window.closed.connect(self._window_closed)
        state.palettes_changed.connect(lambda: self.setIcon(app.windowIcon()))
        self.show()

    def show_window(self) -> None:
        self.window.showNormal() if self.window.isMinimized() else self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _clicked(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason != QSystemTrayIcon.ActivationReason.Context:
            self.show_window()

    def _window_closed(self) -> None:
        if not self.state.keep_in_tray:
            self.app.quit()
        elif not self.explained:
            self.explained = True
            self.state.database.save_setting("explained_tray", True)
            self.showMessage("ChronIQ is still recording", "Find it next to the clock.")
