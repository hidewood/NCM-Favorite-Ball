from __future__ import annotations

import ctypes
import sys
import traceback
from pathlib import Path


ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
DATA_DIR = ROOT / "data"
LOG_FILE = DATA_DIR / "app_startup.log"

ERROR_ALREADY_EXISTS = 183
MUTEX_NAME = r"Local\NCMFavoriteBall_1_0"


def _create_single_instance_mutex():
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p

    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        raise ctypes.WinError()

    already_exists = kernel32.GetLastError() == ERROR_ALREADY_EXISTS
    return handle, already_exists


def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if "--watch" in sys.argv[1:]:
        from startup_watcher import main as watcher_main
        return int(watcher_main())

    root_str = str(ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)

    mutex = None
    try:
        mutex, already_exists = _create_single_instance_mutex()

        # If another copy is already running, do not start a second ball.
        # The existing process owns data/app.ready.
        if already_exists:
            return 0

        from app.main import main as app_main
        return int(app_main())
    except Exception:
        LOG_FILE.write_text(
            "NCM Favorite Ball startup failure\n\n"
            + traceback.format_exc(),
            encoding="utf-8",
        )
        return 1
    finally:
        if mutex:
            try:
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(mutex))
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
