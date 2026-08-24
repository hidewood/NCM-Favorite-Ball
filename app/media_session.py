from __future__ import annotations

import asyncio
import re

from .cloudmusic_control import cdp_port_open, read_current_track
from .config import Config
from .models import Track
from .song_matcher import normalize_loose
from .window_title_reader import read_current_track_from_title, send_global_media_key, send_media_appcommand

SOURCE_HINTS = ("cloudmusic", "netease", "music.163", "163music")
MAX_THUMBNAIL_BYTES = 20 * 1024 * 1024


def _is_netease_session(session) -> bool:
    source = (
        getattr(session, "source_app_user_model_id", "")
        or ""
    ).lower()
    return any(hint in source for hint in SOURCE_HINTS)


def _normalized_artist(value: str) -> str:
    value = normalize_loose(value)
    return " ".join(re.sub(r"[,，&、;；]+", " ", value).split())


def _matches_reference(reference: Track | None, title: str, artist: str) -> bool:
    if reference is None:
        return True
    if normalize_loose(reference.title) != normalize_loose(title):
        return False
    if reference.artist:
        return bool(artist) and (
            _normalized_artist(reference.artist) == _normalized_artist(artist)
        )
    return True


async def _thumbnail_bytes(properties) -> bytes:
    thumbnail = getattr(properties, "thumbnail", None)
    if thumbnail is None:
        return b""

    stream = None
    reader = None
    try:
        from winrt.windows.storage.streams import DataReader

        stream = await thumbnail.open_read_async()
        size = int(getattr(stream, "size", 0) or 0)
        if size <= 0 or size > MAX_THUMBNAIL_BYTES:
            return b""

        reader = DataReader(stream.get_input_stream_at(0))
        loaded = int(await reader.load_async(size))
        if loaded <= 0 or loaded > MAX_THUMBNAIL_BYTES:
            return b""

        data = bytearray(loaded)
        reader.read_bytes(data)
        return bytes(data)
    except Exception:
        return b""
    finally:
        if reader is not None:
            try:
                reader.close()
            except Exception:
                pass
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass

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

async def _windows_media_track_async(reference: Track | None = None) -> Track:
    _, candidates = await _manager_and_candidates()
    for session in candidates:
        if not _is_netease_session(session):
            continue
        try:
            props = await session.try_get_media_properties_async()
            title = (props.title or "").strip()
            artist = (props.artist or "").strip()
            if title and _matches_reference(reference, title, artist):
                return Track(
                    title=title,
                    artist=artist or (reference.artist if reference else ""),
                    album=(props.album_title or "").strip(),
                    source="netease-windows-media",
                    cover_data=await _thumbnail_bytes(props),
                )
        except Exception:
            continue
    raise RuntimeError("Windows 媒体会话中没有匹配的网易云当前歌曲。")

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
    window_track = None
    try:
        window_track = read_current_track_from_title()
    except Exception as exc:
        errors.append(f"窗口标题: {exc}")
    try:
        return asyncio.run(_windows_media_track_async(window_track))
    except Exception as exc: errors.append(f"Windows媒体会话: {exc}")
    if window_track is not None:
        return window_track
    raise RuntimeError("未读取到当前歌曲。" + " / ".join(errors[-2:]))
