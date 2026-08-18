from __future__ import annotations

import asyncio

from .cloudmusic_control import cdp_port_open, read_current_track
from .config import Config
from .models import Track
from .window_title_reader import read_current_track_from_title, send_global_media_key, send_media_appcommand

SOURCE_HINTS = ("cloudmusic", "netease", "music.163", "163music")

async def _manager_and_candidates():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager
    manager = await GlobalSystemMediaTransportControlsSessionManager.request_async()
    sessions = list(manager.get_sessions())
    preferred, others = [], []
    for session in sessions:
        source = (getattr(session, "source_app_user_model_id", "") or "").lower()
        (preferred if any(h in source for h in SOURCE_HINTS) else others).append(session)
    candidates = list(preferred)
    current = manager.get_current_session()
    if current is not None and current not in candidates:
        candidates.append(current)
    candidates.extend(s for s in others if s not in candidates)
    return manager, candidates

async def _windows_media_track_async() -> Track:
    _, candidates = await _manager_and_candidates()
    for session in candidates:
        try:
            props = await session.try_get_media_properties_async()
            title = (props.title or "").strip()
            if title:
                return Track(title=title, artist=(props.artist or "").strip(), album=(props.album_title or "").strip(), source="windows-media")
        except Exception:
            continue
    raise RuntimeError("Windows 媒体会话中没有当前歌曲。")

async def _control_windows_media_async(action: str) -> bool:
    """
    Control ONLY a NetEase/CloudMusic media session.

    The old implementation also tried the system's current/other media
    sessions. If another app owned that session, Windows could report success
    while CloudMusic itself did nothing.
    """
    _, candidates = await _manager_and_candidates()

    netease_candidates = []
    for session in candidates:
        source = (
            getattr(session, "source_app_user_model_id", "")
            or ""
        ).lower()
        if any(hint in source for hint in SOURCE_HINTS):
            netease_candidates.append(session)

    method_name = {
        "previous": "try_skip_previous_async",
        "toggle": "try_toggle_play_pause_async",
        "next": "try_skip_next_async",
    }.get(action)
    if not method_name:
        raise ValueError(f"未知播放控制动作：{action}")

    for session in netease_candidates:
        try:
            ok = await getattr(session, method_name)()
            if bool(ok):
                return True
        except Exception:
            continue

    return False

def control_playback(action: str) -> None:
    normalized = str(action or "").strip().lower()
    if normalized not in {"previous", "toggle", "next"}:
        raise RuntimeError("不支持的播放控制动作。")
    # 1) Preferred: NetEase-specific Windows media session.
    try:
        if asyncio.run(_control_windows_media_async(normalized)):
            return
    except Exception:
        pass

    # 2) Most robust fallback for desktop players: simulate the Windows
    # hardware media key (Prev / PlayPause / Next).
    if send_global_media_key(normalized):
        return

    # 3) Last fallback: targeted WM_APPCOMMAND to a CloudMusic window.
    if send_media_appcommand(normalized):
        return

    raise RuntimeError("网易云当前没有响应播放控制，请确认客户端正在运行。")

def get_now_playing(config: Config) -> Track:
    errors: list[str] = []
    if cdp_port_open(config.cdp_port, timeout=0.03):
        try: return read_current_track(config.cdp_port)
        except Exception as exc: errors.append(f"CDP: {exc}")
    try: return read_current_track_from_title()
    except Exception as exc: errors.append(f"窗口标题: {exc}")
    try: return asyncio.run(_windows_media_track_async())
    except Exception as exc: errors.append(f"Windows媒体会话: {exc}")
    raise RuntimeError("未读取到当前歌曲。" + " / ".join(errors[-2:]))
