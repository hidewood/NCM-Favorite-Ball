from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path


ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
MUTEX_NAME = r"Local\NCMFavoriteBall_StartupWatcher"
ERROR_ALREADY_EXISTS = 183


def _single_instance():
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle:
        raise ctypes.WinError()
    return handle, kernel32.GetLastError() == ERROR_ALREADY_EXISTS


def main() -> int:
    root_text = str(ROOT)
    if root_text not in sys.path:
        sys.path.insert(0, root_text)

    handle = None
    try:
        handle, already_exists = _single_instance()
        if already_exists:
            return 0

        from app.process_watcher import is_netease_running

        frozen = bool(getattr(sys, "frozen", False))
        if frozen:
            launch_command = [str(Path(sys.executable).resolve())]
        else:
            pythonw = ROOT / ".runtime" / "python" / "pythonw.exe"
            launcher = ROOT / "launcher.py"
            if not pythonw.is_file() or not launcher.is_file():
                return 1
            launch_command = [str(pythonw), str(launcher)]

        while True:
            if is_netease_running():
                env = dict(os.environ)
                env["NCMFB_WATCHER_LAUNCH"] = "1"
                subprocess.Popen(launch_command, cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return 0

            time.sleep(0.35)
    finally:
        if handle:
            try:
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(handle))
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
