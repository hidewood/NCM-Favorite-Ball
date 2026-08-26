from __future__ import annotations

import base64
import ctypes
import json
import os
import sys
from ctypes import wintypes
from pathlib import Path
from typing import Any


APP_NAME = "NCMFavoriteBall"
CRYPTPROTECT_UI_FORBIDDEN = 0x1


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


DATA_DIR = project_root() / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_FILE = DATA_DIR / "config.json"
COOKIE_FILE = DATA_DIR / "netease_cookie.dpapi"

DEFAULT_CONFIG: dict[str, Any] = {
    "api_base_url": "http://127.0.0.1:3000",
    "api_port": 3000,
    "cdp_port": 9223,
    "ball_x": None,
    "ball_y": None,
    "cloudmusic_exe": "",
    "auto_launch_netease": True,
    "auto_precise_recognition": True,
    "theme_mode": "light",
    "wallpaper_path": r"C:\Users\HIDE\Pictures\Cat Wallpaper\【哲风壁纸】交通锥-城市街道.png",
    "recent_playlist_ids": [],
}


class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _blob_from_bytes(data: bytes):
    buffer = ctypes.create_string_buffer(data, len(data))
    blob = DATA_BLOB(
        cbData=len(data),
        pbData=ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)),
    )
    return blob, buffer


def _dpapi_functions():
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL

    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL

    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return crypt32, kernel32


def _protect(data: bytes) -> bytes:
    if not data:
        return b""

    crypt32, kernel32 = _dpapi_functions()
    in_blob, in_buffer = _blob_from_bytes(data)
    out_blob = DATA_BLOB()

    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "NCMFavoriteBall NetEase Cookie",
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out_blob.pbData, ctypes.c_void_p))


def _unprotect(data: bytes) -> bytes:
    if not data:
        return b""

    crypt32, kernel32 = _dpapi_functions()
    in_blob, in_buffer = _blob_from_bytes(data)
    out_blob = DATA_BLOB()
    description = wintypes.LPWSTR()

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        ctypes.byref(description),
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out_blob.pbData, ctypes.c_void_p))
        if description:
            kernel32.LocalFree(ctypes.cast(description, ctypes.c_void_p))


class Config:
    def __init__(self) -> None:
        self.data = dict(DEFAULT_CONFIG)
        self.load()

    def load(self) -> None:
        if not CONFIG_FILE.exists():
            return
        try:
            saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                self.data.update(saved)
        except Exception:
            pass

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        temporary = CONFIG_FILE.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporary, CONFIG_FILE)

    @property
    def api_base_url(self) -> str:
        return str(self.data.get("api_base_url") or "http://127.0.0.1:3000").rstrip("/")

    @property
    def api_port(self) -> int:
        try:
            return int(self.data.get("api_port") or 3000)
        except (TypeError, ValueError):
            return 3000

    @property
    def cdp_port(self) -> int:
        try:
            return int(self.data.get("cdp_port") or 9223)
        except (TypeError, ValueError):
            return 9223

    def set_cdp_port(self, port: int) -> None:
        port = int(port)
        if port != self.cdp_port:
            self.data["cdp_port"] = port
            self.save()

    @property
    def cloudmusic_exe(self) -> str:
        return str(self.data.get("cloudmusic_exe") or "")

    @property
    def auto_launch_netease(self) -> bool:
        return bool(self.data.get("auto_launch_netease", True))

    @property
    def auto_precise_recognition(self) -> bool:
        return bool(self.data.get("auto_precise_recognition", True))

    def set_auto_precise_recognition(self, enabled: bool) -> None:
        value = bool(enabled)
        if value != self.auto_precise_recognition:
            self.data["auto_precise_recognition"] = value
            self.save()

    @property
    def theme_mode(self) -> str:
        value = str(self.data.get("theme_mode") or "light").lower()
        return value if value in {"light", "dark", "lake"} else "light"

    def set_theme_mode(self, mode: str) -> None:
        value = str(mode or "light").lower()
        if value not in {"light", "dark", "lake"}:
            value = "light"
        if value != self.theme_mode:
            self.data["theme_mode"] = value
            self.save()

    @property
    def wallpaper_path(self) -> str:
        return str(self.data.get("wallpaper_path") or "")

    def set_wallpaper_path(self, path: str) -> None:
        value = str(Path(path).resolve()) if path else ""
        if value != self.wallpaper_path:
            self.data["wallpaper_path"] = value
            self.save()

    def set_cloudmusic_exe(self, path: str) -> None:
        normalized = str(Path(path).resolve()) if path else ""
        if normalized and normalized != self.cloudmusic_exe:
            self.data["cloudmusic_exe"] = normalized
            self.save()

    def set_ball_position(self, x: int, y: int) -> None:
        self.data["ball_x"] = int(x)
        self.data["ball_y"] = int(y)
        self.save()

    def recent_playlist_ids(self) -> list[int]:
        values = self.data.get("recent_playlist_ids") or []
        result = []
        for value in values:
            try:
                result.append(int(value))
            except (TypeError, ValueError):
                continue
        return result[:5]

    def remember_playlist(self, playlist_id: int) -> None:
        values = [int(playlist_id)]
        values.extend(x for x in self.recent_playlist_ids() if x != int(playlist_id))
        self.data["recent_playlist_ids"] = values[:5]
        self.save()

    def get_cookie(self) -> str:
        if not COOKIE_FILE.exists():
            return ""
        try:
            encrypted = base64.b64decode(COOKIE_FILE.read_bytes().strip())
            return _unprotect(encrypted).decode("utf-8")
        except Exception:
            return ""

    def set_cookie(self, cookie: str) -> None:
        if not cookie:
            raise ValueError("Cookie 为空。")
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        temporary = COOKIE_FILE.with_suffix(".dpapi.tmp")
        temporary.write_bytes(base64.b64encode(_protect(cookie.encode("utf-8"))))
        os.replace(temporary, COOKIE_FILE)

    def clear_cookie(self) -> None:
        try:
            COOKIE_FILE.unlink(missing_ok=True)
        except Exception:
            pass
