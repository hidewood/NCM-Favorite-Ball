from __future__ import annotations

import sys
import winreg
from pathlib import Path

from .config import project_root


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "NCMFavoriteBallWatcher"


def watcher_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --watch'
    root = project_root()
    pythonw = root / ".runtime" / "python" / "pythonw.exe"
    watcher = root / "startup_watcher.py"
    return f'"{pythonw}" "{watcher}"'


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY,
            0,
            winreg.KEY_READ,
        ) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return str(value).strip() == watcher_command()
    except OSError:
        return False


def enable() -> None:
    root = project_root()
    if not getattr(sys, "frozen", False):
        pythonw = root / ".runtime" / "python" / "pythonw.exe"
        watcher = root / "startup_watcher.py"
        if not pythonw.is_file():
            raise RuntimeError("便携 Python 尚未准备完成，请先正常启动一次工具。")
        if not watcher.is_file():
            raise RuntimeError("startup_watcher.py 不存在。")
    command = watcher_command()

    with winreg.CreateKey(
        winreg.HKEY_CURRENT_USER,
        RUN_KEY,
    ) as key:
        winreg.SetValueEx(
            key,
            VALUE_NAME,
            0,
            winreg.REG_SZ,
            command,
        )


def disable() -> None:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY,
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, VALUE_NAME)
    except FileNotFoundError:
        pass
    except OSError as exc:
        # Missing value is fine; other errors should surface.
        if getattr(exc, "winerror", None) not in (2, None):
            raise


def main() -> int:
    action = (sys.argv[1] if len(sys.argv) > 1 else "status").lower()

    if action == "enable":
        enable()
        print("enabled")
        return 0
    if action == "disable":
        disable()
        print("disabled")
        return 0
    if action == "status":
        print("enabled" if is_enabled() else "disabled")
        return 0

    print("usage: python -m app.autostart [enable|disable|status]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
