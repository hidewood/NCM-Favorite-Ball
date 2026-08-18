from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

from .models import Track
from .process_watcher import iter_netease_processes


user32 = ctypes.windll.user32
EnumWindowsProc = ctypes.WINFUNCTYPE(
    wintypes.BOOL,
    wintypes.HWND,
    wintypes.LPARAM,
)

GENERIC_TITLES = {
    "网易云音乐",
    "网易云音乐 · 音乐的力量",
    "netease cloudmusic",
    "cloudmusic",
}


def _netease_pids() -> set[int]:
    result: set[int] = set()
    for proc in iter_netease_processes():
        try:
            result.add(int(proc.pid))
        except Exception:
            continue
    return result


def netease_windows() -> list[tuple[int, str]]:
    pids = _netease_pids()
    if not pids: return []
    result: list[tuple[int, str]] = []
    @EnumWindowsProc
    def callback(hwnd, lparam):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) not in pids: return True
        length = int(user32.GetWindowTextLengthW(hwnd))
        title = ""
        if length > 0:
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            title = buffer.value.strip()
        result.append((int(hwnd), title))
        return True
    user32.EnumWindows(callback, 0)
    return result

def send_global_media_key(action: str) -> bool:
    """
    Simulate the standard Windows hardware media keys.

    This works with many desktop players even when they do not expose a
    controllable GSMTC session.
    """
    keys = {
        "next": 0xB0,      # VK_MEDIA_NEXT_TRACK
        "previous": 0xB1,  # VK_MEDIA_PREV_TRACK
        "toggle": 0xB3,    # VK_MEDIA_PLAY_PAUSE
    }
    vk = keys.get(str(action or "").lower())
    if vk is None:
        return False

    KEYEVENTF_KEYUP = 0x0002

    try:
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.025)
        user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        return True
    except Exception:
        return False


def send_media_appcommand(action: str) -> bool:
    WM_APPCOMMAND = 0x0319
    command = {"next": 11, "previous": 12, "toggle": 14}.get(str(action or "").lower())
    if command is None: return False
    windows = netease_windows()
    if not windows: return False
    hwnd = next((h for h, title in windows if " - " in title), windows[0][0])
    try:
        user32.SendMessageW(wintypes.HWND(hwnd), WM_APPCOMMAND, wintypes.WPARAM(hwnd), wintypes.LPARAM(command << 16))
        return True
    except Exception:
        return False

def window_titles() -> list[str]:
    pids = _netease_pids()
    if not pids:
        return []

    titles: list[str] = []

    @EnumWindowsProc
    def callback(hwnd, lparam):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) not in pids:
            return True

        length = int(user32.GetWindowTextLengthW(hwnd))
        if length <= 0:
            return True

        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value.strip()

        if title and title not in titles:
            titles.append(title)
        return True

    user32.EnumWindows(callback, 0)
    return titles


def _candidate_title() -> str:
    titles = window_titles()

    candidates = [
        title
        for title in titles
        if " - " in title and title.casefold() not in GENERIC_TITLES
    ]
    if candidates:
        return max(candidates, key=len)

    nongeneric = [
        title
        for title in titles
        if title.casefold() not in GENERIC_TITLES
    ]
    return max(nongeneric, key=len) if nongeneric else ""


def read_current_track_from_title() -> Track:
    title = _candidate_title()
    if not title:
        raise RuntimeError(
            "网易云窗口标题中暂时没有当前歌曲信息。请确认歌曲正在播放。"
        )

    if " - " in title:
        song, artist = title.rsplit(" - ", 1)
        song = song.strip()
        artist = artist.strip()
    else:
        song = title.strip()
        artist = ""

    if not song or song.casefold() in GENERIC_TITLES:
        raise RuntimeError(
            "网易云窗口标题中暂时没有当前歌曲信息。请确认歌曲正在播放。"
        )

    return Track(
        title=song,
        artist=artist,
        album="",
        source="netease-window-title",
        netease_id=None,
        cover_url="",
    )


def title_reader_available() -> bool:
    try:
        return bool(_candidate_title())
    except Exception:
        return False
