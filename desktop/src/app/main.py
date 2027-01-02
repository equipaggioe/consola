"""Consola's entry point."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app import theme
from app.services import own_runners, params_store, threads
from app.services.envfile import Config
from app.services.startup import prepare
from app.windows.main_window import MainWindow


def main() -> None:
    # Enable high-DPI scaling
    """Create the QApplication and open the main window."""
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    prepare(app)

    # Apply the theme
    theme.apply(app)

    # Show main window
    # Entering a tab runs the tools its buttons use, in the background,
    # and the repos open once the window is on screen.
    window = MainWindow(check_tools=True, defer_repos=True)
    window.show()

    window.backup_schedule.start()

    # The runners of this PC as their mode says: those of `consola` run
    # only while Consola is open (`services/own_runners.py`).
    distro = Config(params_store.machine_env()).get("WSL_RUNNER_DISTRO")
    own_runners.start(distro)
    app.aboutToQuit.connect(lambda: own_runners.stop(distro))

    threads.leave(app.exec())


if __name__ == "__main__":
    main()
