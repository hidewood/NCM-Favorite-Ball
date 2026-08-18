from __future__ import annotations

import json
import os
import sys
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from .config import DATA_DIR
from .ui import AppController


READY_FILE = DATA_DIR / "app.ready"


def _remove_ready_file() -> None:
    try:
        READY_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def _mark_ready() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "pid": os.getpid(),
        "python": sys.executable,
        "started_at": time.time(),
    }
    READY_FILE.write_text(
        json.dumps(payload, ensure_ascii=False),
        encoding="utf-8",
    )


def main() -> int:
    # Any stale file from a previous abnormal exit is removed before this
    # process establishes its own ready handshake.
    _remove_ready_file()

    app = QApplication(sys.argv)
    app.setApplicationName("NCM Favorite Ball")
    app.setQuitOnLastWindowClosed(False)

    controller = AppController(app)
    app._ncm_controller = controller

    # Written only after Qt has actually entered its event loop.
    QTimer.singleShot(0, _mark_ready)

    app.aboutToQuit.connect(controller.api_server.stop)
    app.aboutToQuit.connect(_remove_ready_file)

    try:
        return app.exec()
    finally:
        _remove_ready_file()


if __name__ == "__main__":
    raise SystemExit(main())
