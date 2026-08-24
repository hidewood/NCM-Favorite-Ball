from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import winreg
from dataclasses import dataclass
from pathlib import Path

import websocket

from .config import Config
from .models import Track
from .process_watcher import (
    is_netease_running,
    running_executable,
    stop_netease_processes,
)


_CDP_LOCK = threading.Lock()
SONG_DETAIL_ENDPOINT = "https://music.163.com/api/song/detail"
CDP_PORT_START = 9223
CDP_PORT_END = 9255


@dataclass(frozen=True)
class PlayerState:
    song_id: int
    position_seconds: float
    duration_seconds: float
    volume_percent: int
    is_playing: bool


def _ensure_localhost_no_proxy() -> None:
    """
    Some proxy/VPN tools configure HTTP_PROXY/HTTPS_PROXY globally.
    urllib and websocket-client can otherwise send 127.0.0.1 traffic to
    that proxy, which turns a local request into a timeout.

    Preserve the user's existing NO_PROXY entries and append localhost.
    """
    required = ["127.0.0.1", "localhost"]
    for key in ("NO_PROXY", "no_proxy"):
        current = [x.strip() for x in os.environ.get(key, "").split(",") if x.strip()]
        lowered = {x.lower() for x in current}
        for item in required:
            if item.lower() not in lowered:
                current.append(item)
        os.environ[key] = ",".join(current)


_ensure_localhost_no_proxy()

# Explicit proxy-free opener for LOCAL Chromium DevTools HTTP only.
# External NetEase HTTPS calls continue to use the normal system networking.
_LOCAL_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _tcp_open(port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def cdp_port_open(port: int, timeout: float = 0.03) -> bool:
    """
    Very cheap transport probe used on the UI hot path.

    Normal CloudMusic shortcut launches do not expose a CDP port. In that
    common case we must not call the slower /json discovery path at all.
    """
    return _tcp_open(int(port), timeout=timeout)


def _port_bindable(port: int) -> bool:
    """
    Return True when nothing is currently listening/bound on this localhost port.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", int(port)))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _targets(port: int) -> list[dict]:
    endpoint = f"http://127.0.0.1:{int(port)}/json"
    try:
        with _LOCAL_HTTP.open(endpoint, timeout=2.0) as response:
            payload = json.load(response)
    except Exception as exc:
        direct_tcp = _tcp_open(port)
        if direct_tcp:
            raise RuntimeError(
                f"端口 {port} 已有程序监听，但没有返回网易云控制接口。"
            ) from exc
        raise RuntimeError(
            f"网易云歌曲识别端口 {port} 尚未监听。"
        ) from exc

    return payload if isinstance(payload, list) else []


def _target(port: int) -> dict:
    targets = _targets(port)
    for target in targets:
        if (
            target.get("type") == "page"
            and str(target.get("url", "")).startswith("orpheus://")
            and target.get("webSocketDebuggerUrl")
        ):
            return target
    raise RuntimeError(
        f"端口 {port} 的 Chromium 控制服务存在，但没有找到网易云 orpheus:// 页面。"
    )


def is_cdp_ready(port: int = 9223) -> bool:
    try:
        _target(port)
        return True
    except Exception:
        return False


def _choose_free_port(config: Config) -> int:
    """
    Prefer the remembered port when it is already our CDP endpoint or is free.
    If another local app owns it, move to the first free port in our range.
    """
    remembered = config.cdp_port

    if is_cdp_ready(remembered):
        return remembered

    if _port_bindable(remembered):
        return remembered

    for port in range(CDP_PORT_START, CDP_PORT_END + 1):
        if port == remembered:
            continue
        if _port_bindable(port):
            config.set_cdp_port(port)
            return port

    raise RuntimeError(
        f"找不到可用的本地歌曲识别端口（{CDP_PORT_START}-{CDP_PORT_END}）。"
    )


def _evaluate(port: int, expression: str):
    target = _target(port)
    ws_url = target["webSocketDebuggerUrl"]

    with _CDP_LOCK:
        connection = websocket.create_connection(
            ws_url,
            timeout=12,
            suppress_origin=True,
            # Ensure websocket-client bypasses any configured proxy.
            http_no_proxy=["127.0.0.1", "localhost"],
        )
        try:
            connection.send(json.dumps({
                "id": 1,
                "method": "Runtime.evaluate",
                "params": {
                    "expression": expression,
                    "returnByValue": True,
                    "awaitPromise": False,
                },
            }))

            while True:
                message = json.loads(connection.recv())
                if message.get("id") != 1:
                    continue

                result = message.get("result") or {}
                if result.get("exceptionDetails"):
                    detail = result["exceptionDetails"]
                    description = (
                        (detail.get("exception") or {}).get("description")
                        or detail.get("text")
                        or "未知 JavaScript 错误"
                    )
                    raise RuntimeError(f"网易云客户端读取失败：{description}")

                return (result.get("result") or {}).get("value")
        finally:
            connection.close()


def _ensure_runtime(port: int) -> None:
    """
    Capture the client's webpack require function.

    Recent CloudMusic 3.x builds still expose webpackJsonp in the main
    orpheus:// renderer, but numeric module IDs can change between releases.
    """
    expression = (
        "(()=>{"
        "if(window.__ncm_ball_require__)return true;"
        "if(typeof webpackJsonp==='undefined')return false;"
        "webpackJsonp.push([[987660],{987660:function(module,exports,require){"
        "window.__ncm_ball_require__=require;}},[[987660]]]);"
        "return Boolean(window.__ncm_ball_require__);"
        "})()"
    )
    if not _evaluate(port, expression):
        raise RuntimeError(
            "已连接网易云控制端口，但当前页面没有暴露 webpackJsonp。"
        )


def _read_store_state(port: int) -> dict:
    """
    Find the CloudMusic state store dynamically instead of assuming module 12.

    Strategy:
    1. Try the old tested module-12 path for speed/backward compatibility.
    2. Scan webpack's loaded module cache (`require.c`).
    3. Look for any export (or one-level nested export) exposing getStore().
    4. Validate the returned object by checking the player-state shape.

    This is much more tolerant of CloudMusic updates that renumber modules.
    """
    _ensure_runtime(port)

    expression = r"""
    (()=>{
      const r = window.__ncm_ball_require__;
      if (!r) {
        return {__error:"NO_REQUIRE"};
      }

      function packStore(s, source) {
        if (!s || !s.playing) return null;

        const p = s.playing.curPlaying || null;
        const t = p && (p.track || {}) || {};
        const artists = (t.artists || t.ar || [])
          .map(x => x && x.name || "")
          .filter(Boolean);
        const albumObj = (t.album || t.al || {});
        const album = albumObj.name || "";
        const cover =
          albumObj.picUrl ||
          t.picUrl ||
          (p && (p.picUrl || p.coverUrl)) ||
          "";

        return {
          __ok: true,
          source: source,
          stateKeys: Object.keys(s).slice(0, 40),
          hasCurPlaying: Boolean(p),
          current: p ? {
            id: Number(p.resourceId || t.id || 0),
            name: t.name || "",
            artist: artists.join(" / "),
            album: album,
            cover: String(cover || "")
          } : null
        };
      }

      function tryCandidate(candidate, source) {
        if (!candidate) return null;
        try {
          if (typeof candidate.getStore === "function") {
            const result = packStore(candidate.getStore(), source);
            if (result) return result;
          }
        } catch (e) {}
        return null;
      }

      // Backward-compatible fast path used by CloudMusic 3.1.24.
      try {
        const oldModule = r(12);
        const oldCandidates = [
          oldModule,
          oldModule && oldModule.a,
          oldModule && oldModule.default
        ];
        for (let i = 0; i < oldCandidates.length; i++) {
          const hit = tryCandidate(oldCandidates[i], "module12:" + i);
          if (hit) return hit;
        }
      } catch (e) {}

      // Dynamic scan of already-loaded webpack modules.
      const cache = r.c || {};
      const moduleIds = Object.keys(cache);

      for (const id of moduleIds) {
        let exp = null;
        try {
          exp = cache[id] && cache[id].exports;
        } catch (e) {
          continue;
        }

        const direct = tryCandidate(exp, "cache:" + id);
        if (direct) return direct;

        if (exp && (typeof exp === "object" || typeof exp === "function")) {
          let keys = [];
          try {
            keys = Object.keys(exp).slice(0, 120);
          } catch (e) {}

          for (const key of keys) {
            let nested = null;
            try {
              nested = exp[key];
            } catch (e) {
              continue;
            }

            const hit = tryCandidate(nested, "cache:" + id + "." + key);
            if (hit) return hit;
          }
        }
      }

      return {
        __error: "STORE_NOT_FOUND",
        webpackCacheSize: moduleIds.length,
        hasModule12: Boolean(cache["12"])
      };
    })()
    """

    result = _evaluate(port, expression)
    if not isinstance(result, dict):
        raise RuntimeError("网易云客户端返回了无法识别的播放器状态。")

    if result.get("__error"):
        raise RuntimeError(
            "已连接网易云，但没有找到播放器状态 Store。"
            f" 内部诊断：{result}"
        )

    return result


def read_player_state(port: int = 9223) -> PlayerState:
    """Read the controls shown in CloudMusic's own player UI."""
    _ensure_runtime(port)

    expression = r"""
    (()=>{
      const r = window.__ncm_ball_require__;
      if (!r) return {__error:"NO_REQUIRE"};

      function playerModel(candidate) {
        try {
          const models = candidate && candidate.app && candidate.app._models;
          if (!Array.isArray(models)) return null;
          return models.find(model => model && model.namespace === "playing") || null;
        } catch (e) {
          return null;
        }
      }

      function tryCandidate(candidate, source) {
        try {
          if (!candidate || typeof candidate.getStore !== "function") return null;
          const state = candidate.getStore();
          const playing = state && state.playing;
          const current = playing && playing.curPlaying;
          const model = playerModel(candidate);
          const effects = model && model.effects || {};
          if (!playing || !current || !model) return null;

          const actionKeys = Object.keys(effects);
          const canSetVolume = actionKeys.some(key => key.endsWith("/setVolume"));
          const canSeek = actionKeys.some(key => key.endsWith("/setPlayingPosition"));
          if (!canSetVolume || !canSeek) return null;

          const track = current.track || {};
          return {
            source,
            songId: Number(current.resourceId || track.id || 0),
            duration: Number(playing.resourceDuration || 0),
            volume: Number(playing.playingVolume),
            playingState: Number(playing.playingState),
          };
        } catch (e) {
          return null;
        }
      }

      function findPlayer() {
        const cached = window.__ncm_ball_player_controller__;
        if (cached) {
          const hit = tryCandidate(cached, "cached");
          if (hit) return hit;
          window.__ncm_ball_player_controller__ = null;
        }

        const cache = r.c || {};
        for (const id of Object.keys(cache)) {
          let exp = null;
          try { exp = cache[id] && cache[id].exports; } catch (e) { continue; }

          const direct = tryCandidate(exp, "cache:" + id);
          if (direct) {
            window.__ncm_ball_player_controller__ = exp;
            return direct;
          }

          if (exp && (typeof exp === "object" || typeof exp === "function")) {
            let keys = [];
            try { keys = Object.keys(exp).slice(0, 120); } catch (e) {}
            for (const key of keys) {
              let nested = null;
              try { nested = exp[key]; } catch (e) { continue; }
              const hit = tryCandidate(nested, "cache:" + id + "." + key);
              if (hit) {
                window.__ncm_ball_player_controller__ = nested;
                return hit;
              }
            }
          }
        }
        return null;
      }

      function readProgress(duration) {
        const cached = window.__ncm_ball_progress_subject__;
        if (cached && typeof cached.getValue === "function") {
          try {
            const value = Number(cached.getValue());
            if (Number.isFinite(value) && value >= 0 &&
                (duration <= 0 || value <= duration + 2)) return value;
          } catch (e) {}
          window.__ncm_ball_progress_subject__ = null;
        }

        const cache = r.c || {};
        const factories = r.m || {};
        const candidates = [];

        for (const id of Object.keys(cache)) {
          let source = "";
          try { source = String(factories[id] || ""); } catch (e) { continue; }
          if (!source.includes("setPlayingPosition") ||
              !source.includes("resourceDuration") ||
              !source.includes("curProcess")) continue;

          let exp = null;
          try { exp = cache[id] && cache[id].exports; } catch (e) { continue; }
          if (!exp || (typeof exp !== "object" && typeof exp !== "function")) continue;

          let keys = [];
          try { keys = Object.keys(exp).slice(0, 80); } catch (e) {}
          for (const key of keys) {
            let subject = null;
            try { subject = exp[key]; } catch (e) { continue; }
            if (!subject || typeof subject.getValue !== "function") continue;
            let value = NaN;
            try { value = Number(subject.getValue()); } catch (e) { continue; }
            if (Number.isFinite(value) && value >= 0 &&
                (duration <= 0 || value <= duration + 2)) {
              candidates.push({subject, value});
            }
          }
        }

        if (!candidates.length) return null;
        window.__ncm_ball_progress_subject__ = candidates[0].subject;
        return candidates[0].value;
      }

      const player = findPlayer();
      if (!player) return {__error:"PLAYER_CONTROLS_NOT_FOUND"};
      player.position = readProgress(player.duration);
      return player;
    })()
    """

    result = _evaluate(port, expression)
    if not isinstance(result, dict):
        raise RuntimeError("网易云客户端返回了无法识别的播放状态。")
    if result.get("__error"):
        raise RuntimeError("当前网易云版本没有提供可用的音量和进度控制接口。")

    song_id = int(result.get("songId") or 0)
    duration = max(0.0, float(result.get("duration") or 0.0))
    raw_position = result.get("position")
    if raw_position is None:
        raise RuntimeError("当前网易云版本没有提供可用的实时播放进度。")
    position = max(0.0, float(raw_position))
    if duration > 0:
        position = min(position, duration)

    raw_volume = float(result.get("volume") or 0.0)
    volume_percent = max(0, min(100, round(raw_volume * 100)))
    return PlayerState(
        song_id=song_id,
        position_seconds=position,
        duration_seconds=duration,
        volume_percent=volume_percent,
        # CloudMusic's player enum is End=-1, Stop=0, Pause=1, Playing=2.
        is_playing=int(result.get("playingState") or 0) == 2,
    )


def _dispatch_player_action(
    port: int,
    action: str,
    payload: dict,
    expected_song_id: int,
) -> None:
    if action not in {"setVolume", "setPlayingPosition"}:
        raise ValueError("不支持的网易云播放器控制动作。")
    if int(expected_song_id) <= 0:
        raise RuntimeError("当前歌曲没有精确 ID，已取消播放器控制。")

    _ensure_runtime(port)
    action_json = json.dumps(action)
    payload_json = json.dumps(payload, separators=(",", ":"))
    expected_json = json.dumps(int(expected_song_id))
    expression = f"""
    (()=>{{
      const r = window.__ncm_ball_require__;
      const actionName = {action_json};
      const expectedSongId = {expected_json};
      const payload = {payload_json};

      function tryCandidate(candidate) {{
        try {{
          if (!candidate || typeof candidate.getStore !== "function" ||
              typeof candidate.getDispatch !== "function") return null;
          const state = candidate.getStore();
          const playing = state && state.playing;
          const current = playing && playing.curPlaying;
          const track = current && current.track || {{}};
          const songId = Number(current && (current.resourceId || track.id) || 0);
          if (!playing || !current) return null;
          if (songId !== expectedSongId) return {{__error:"SONG_CHANGED", songId}};

          const models = candidate.app && candidate.app._models;
          const model = Array.isArray(models)
            ? models.find(item => item && item.namespace === "playing")
            : null;
          const effectName = "playing/" + actionName;
          if (!model || !model.effects || !model.effects[effectName]) return null;

          candidate.getDispatch()({{type: effectName, payload}});
          return {{__ok:true, songId}};
        }} catch (e) {{
          return null;
        }}
      }}

      const cache = r && r.c || {{}};
      let songChanged = null;

      const cached = window.__ncm_ball_player_controller__;
      if (cached) {{
        const hit = tryCandidate(cached);
        if (hit && hit.__ok) return hit;
        if (hit && hit.__error === "SONG_CHANGED") return hit;
        window.__ncm_ball_player_controller__ = null;
      }}

      for (const id of Object.keys(cache)) {{
        let exp = null;
        try {{ exp = cache[id] && cache[id].exports; }} catch (e) {{ continue; }}
        const direct = tryCandidate(exp);
        if (direct && direct.__ok) {{
          window.__ncm_ball_player_controller__ = exp;
          return direct;
        }}
        if (direct && direct.__error === "SONG_CHANGED") songChanged = direct;

        if (exp && (typeof exp === "object" || typeof exp === "function")) {{
          let keys = [];
          try {{ keys = Object.keys(exp).slice(0, 120); }} catch (e) {{}}
          for (const key of keys) {{
            let nested = null;
            try {{ nested = exp[key]; }} catch (e) {{ continue; }}
            const hit = tryCandidate(nested);
            if (hit && hit.__ok) {{
              window.__ncm_ball_player_controller__ = nested;
              return hit;
            }}
            if (hit && hit.__error === "SONG_CHANGED") songChanged = hit;
          }}
        }}
      }}
      return songChanged || {{__error:"ACTION_NOT_FOUND"}};
    }})()
    """

    result = _evaluate(port, expression)
    if isinstance(result, dict) and result.get("__ok"):
        return
    if isinstance(result, dict) and result.get("__error") == "SONG_CHANGED":
        raise RuntimeError("歌曲已经切换，已取消本次播放器控制。")
    raise RuntimeError("当前网易云版本不支持这项播放器控制。")


def set_player_volume(
    port: int,
    volume_percent: int,
    expected_song_id: int,
) -> None:
    volume_percent = max(0, min(100, int(volume_percent)))
    _dispatch_player_action(
        port,
        "setVolume",
        {"volume": volume_percent / 100.0},
        expected_song_id,
    )


def seek_player(
    port: int,
    position_seconds: float,
    expected_song_id: int,
) -> None:
    position_seconds = max(0.0, float(position_seconds))
    _dispatch_player_action(
        port,
        "setPlayingPosition",
        {"duration": position_seconds},
        expected_song_id,
    )


def read_current_track(port: int = 9223) -> Track:
    state = _read_store_state(port)
    current = state.get("current")

    if not isinstance(current, dict):
        source = state.get("source") or "unknown"
        raise RuntimeError(
            f"已找到网易云播放器 Store（{source}），"
            "但 curPlaying 当前为空。请确认歌曲正在实际播放。"
        )

    song_id = int(current.get("id") or 0)
    client_title = str(current.get("name") or "").strip()
    client_artist = str(current.get("artist") or "").strip()
    client_album = str(current.get("album") or "").strip()
    client_cover = str(current.get("cover") or "").strip()

    if song_id <= 0 and not client_title:
        raise RuntimeError(
            "已找到网易云播放器 Store，但当前歌曲没有 ID 或标题。"
        )

    title = client_title
    artist = client_artist
    album = client_album
    cover_url = client_cover

    # Optional metadata enrichment only. Never let an external HTTPS request
    # make current-song detection fail.
    if song_id > 0 and (not title or not artist or not cover_url):
        try:
            detail_title, detail_artist, detail_album, detail_cover = _song_detail(song_id)
            title = title or detail_title
            artist = artist or detail_artist
            album = album or detail_album
            cover_url = cover_url or detail_cover
        except Exception:
            pass

    return Track(
        title=title or f"网易云歌曲 {song_id}",
        artist=artist,
        album=album,
        source=f"netease-client:{state.get('source') or 'dynamic-store'}",
        netease_id=song_id or None,
        cover_url=cover_url,
    )

def _song_detail(song_id: int) -> tuple[str, str, str, str]:
    params = urllib.parse.urlencode({
        "ids": json.dumps([int(song_id)], separators=(",", ":")),
    })
    request = urllib.request.Request(
        f"{SONG_DETAIL_ENDPOINT}?{params}",
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Referer": "https://music.163.com/",
        },
    )

    with urllib.request.urlopen(request, timeout=5) as response:
        payload = json.load(response)

    songs = payload.get("songs") or []
    if not songs:
        return "", "", "", ""

    song = songs[0]
    title = str(song.get("name") or "")
    artists = song.get("artists") or song.get("ar") or []
    artist = " / ".join(
        str(item.get("name"))
        for item in artists
        if isinstance(item, dict) and item.get("name")
    )
    album_obj = song.get("album") or song.get("al") or {}
    album = str(album_obj.get("name") or "")
    cover_url = str(album_obj.get("picUrl") or "")
    return title, artist, album, cover_url


def _registry_candidates() -> list[Path]:
    result: list[Path] = []
    roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]

    for hive, base in roots:
        try:
            key = winreg.OpenKey(hive, base)
        except OSError:
            continue

        try:
            for index in range(winreg.QueryInfoKey(key)[0]):
                try:
                    sub_name = winreg.EnumKey(key, index)
                    sub = winreg.OpenKey(key, sub_name)
                    try:
                        display, _ = winreg.QueryValueEx(sub, "DisplayName")
                    except OSError:
                        continue

                    display_text = str(display)
                    lowered = display_text.lower()
                    if "cloudmusic" not in lowered and "网易云" not in display_text:
                        continue

                    for field in ("InstallLocation", "DisplayIcon"):
                        try:
                            value, _ = winreg.QueryValueEx(sub, field)
                        except OSError:
                            continue

                        raw = str(value).strip().strip('"').split(",")[0]
                        path = Path(raw)
                        if path.is_dir():
                            path = path / "cloudmusic.exe"
                        result.append(path)
                except OSError:
                    continue
        finally:
            winreg.CloseKey(key)

    return result


def find_executable(config: Config) -> Path | None:
    candidates: list[Path] = []

    running = running_executable()
    if running:
        config.set_cloudmusic_exe(running)
        candidates.append(Path(running))

    if config.cloudmusic_exe:
        candidates.append(Path(config.cloudmusic_exe))

    candidates.extend([
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        / "NetEase" / "CloudMusic" / "cloudmusic.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
        / "NetEase" / "CloudMusic" / "cloudmusic.exe",
        Path.home() / "AppData" / "Local" / "NetEase" / "CloudMusic" / "cloudmusic.exe",
        Path.home() / "AppData" / "Local" / "Programs" / "NetEase" / "CloudMusic" / "cloudmusic.exe",
    ])
    candidates.extend(_registry_candidates())

    seen: set[str] = set()
    for candidate in candidates:
        try:
            normalized = str(candidate.resolve()).lower()
        except Exception:
            normalized = str(candidate).lower()

        if normalized in seen:
            continue
        seen.add(normalized)

        if candidate.is_file():
            config.set_cloudmusic_exe(str(candidate))
            return candidate.resolve()

    return None


def _main_process_command_line(port: int | None = None) -> str:
    """Return the command line of the main CloudMusic process when visible."""
    try:
        import psutil
        for proc in psutil.process_iter(["name", "cmdline"]):
            try:
                if (proc.info.get("name") or "").lower() != "cloudmusic.exe":
                    continue
                cmd = [str(x) for x in (proc.info.get("cmdline") or [])]
                if any(x.startswith("--type=") for x in cmd):
                    continue
                line = " ".join(cmd)
                if port is None or f"--remote-debugging-port={int(port)}" in line:
                    return line
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                continue
    except Exception:
        pass
    return ""


def _spawn(executable: Path, port: int) -> None:
    subprocess.Popen(
        [
            str(executable),
            "--remote-debugging-address=127.0.0.1",
            f"--remote-debugging-port={int(port)}",
        ],
        cwd=str(executable.parent),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _wait_ready(port: int, wait_seconds: float) -> bool:
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        if is_cdp_ready(port):
            return True
        time.sleep(0.35)
    return False


def launch_with_cdp(config: Config, wait_seconds: float = 14.0) -> None:
    if is_cdp_ready(config.cdp_port):
        return

    if is_netease_running():
        running = running_executable()
        if running:
            config.set_cloudmusic_exe(running)
        raise RuntimeError("网易云已经运行，但当前进程没有开启歌曲识别通道。")

    executable = find_executable(config)
    if executable is None:
        raise RuntimeError("没有找到 cloudmusic.exe。")

    port = _choose_free_port(config)
    config.set_cdp_port(port)
    _spawn(executable, port)
    time.sleep(1.0)

    if _wait_ready(port, wait_seconds):
        return

    raise RuntimeError(
        f"网易云已启动，但本地歌曲识别通道 {port} 没有就绪。"
    )


def restart_with_cdp(config: Config, wait_seconds: float = 18.0) -> None:
    executable = find_executable(config)
    if executable is None:
        raise RuntimeError("没有找到 cloudmusic.exe。")

    stop_netease_processes()
    time.sleep(0.8)

    port = _choose_free_port(config)
    config.set_cdp_port(port)
    _spawn(executable, port)
    time.sleep(1.0)

    if _wait_ready(port, wait_seconds):
        return

    # One retry on another free port. This handles a late process binding the
    # selected port between selection and Chromium startup.
    stop_netease_processes()
    time.sleep(0.8)

    # Mark the previous port as unavailable for this retry by selecting a new
    # free port explicitly.
    retry_port = None
    for candidate in range(CDP_PORT_START, CDP_PORT_END + 1):
        if candidate == port:
            continue
        if _port_bindable(candidate):
            retry_port = candidate
            break

    if retry_port is None:
        raise RuntimeError(
            f"网易云歌曲识别启动失败，且没有备用端口可用。"
        )

    config.set_cdp_port(retry_port)
    _spawn(executable, retry_port)

    if _wait_ready(retry_port, wait_seconds):
        return

    observed = _main_process_command_line()
    detail = f" 当前主进程命令行：{observed}" if observed else ""
    raise RuntimeError(
        "网易云自动重启后，Chromium 控制接口仍未响应。"
        + detail
    )


def diagnostic_state(config: Config) -> dict:
    port = config.cdp_port
    state = {
        "port": port,
        "tcp_open": _tcp_open(port),
        "cdp_ready": False,
        "target_url": "",
        "error": "",
    }

    try:
        target = _target(port)
        state["cdp_ready"] = True
        state["target_url"] = str(target.get("url") or "")
    except Exception as exc:
        state["error"] = str(exc)

    return state
