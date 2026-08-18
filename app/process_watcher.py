from __future__ import annotations

from pathlib import Path

import psutil


PROCESS_NAMES = {"cloudmusic.exe", "neteasecloudmusic.exe"}


def _is_match(name: str) -> bool:
    name = (name or "").lower()
    return name in PROCESS_NAMES or ("cloudmusic" in name and name.endswith(".exe"))


def iter_netease_processes():
    for proc in psutil.process_iter(["name", "exe"]):
        try:
            if _is_match(proc.info.get("name") or ""):
                yield proc
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue


def is_netease_running() -> bool:
    return next(iter_netease_processes(), None) is not None


def running_executable() -> str:
    proc = next(iter_netease_processes(), None)
    if proc is None:
        return ""
    try:
        exe = proc.exe()
        return str(Path(exe).resolve()) if exe else ""
    except Exception:
        try:
            exe = proc.info.get("exe") or ""
            return str(Path(exe).resolve()) if exe else ""
        except Exception:
            return ""


def stop_netease_processes(timeout: float = 6.0) -> None:
    """
    Fully stop every CloudMusic process before relaunching with CDP flags.

    Waiting after kill matters for single-instance desktop apps: launching a
    replacement too early can cause the previous instance to absorb the new
    command line and reopen without our debugging flags.
    """
    import time

    procs = list(iter_netease_processes())
    if not procs:
        return

    for proc in procs:
        try:
            proc.terminate()
        except Exception:
            pass

    _, alive = psutil.wait_procs(procs, timeout=timeout)

    for proc in alive:
        try:
            proc.kill()
        except Exception:
            pass

    if alive:
        psutil.wait_procs(alive, timeout=3.0)

    deadline = time.time() + 2.5
    while time.time() < deadline:
        if not is_netease_running():
            return
        time.sleep(0.1)
