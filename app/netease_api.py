from __future__ import annotations

from io import BytesIO
from pathlib import Path
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests

from .config import Config
from .models import Playlist, Track
from .song_matcher import artists_of, choose_best, strict_candidate_match


class NeteaseApiError(RuntimeError):
    pass


class NeteaseApi:
    def __init__(self, config: Config) -> None:
        self.config = config

        # QR login is stateful. Keep one HTTP session for key/create/check
        # and all later API calls.
        self.session = requests.Session()

        # This session talks only to the local api-enhanced HTTP server.
        # Do not let Windows/system proxy variables hijack 127.0.0.1.
        self.session.trust_env = False

    def _request(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        auth: bool = False,
        timeout: float = 10.0,
    ) -> dict[str, Any]:
        query = dict(params or {})
        query.setdefault("timestamp", int(time.time() * 1000))

        if auth:
            cookie = self.config.get_cookie()
            if not cookie:
                raise NeteaseApiError("尚未登录网易云收藏服务。")
            query["cookie"] = cookie

        try:
            response = self.session.get(
                f"{self.config.api_base_url}{path}",
                params=query,
                timeout=timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as exc:
            raise NeteaseApiError("本地网易云收藏服务尚未就绪。") from exc
        except ValueError as exc:
            raise NeteaseApiError("本地网易云收藏服务返回了无效数据。") from exc

        if not isinstance(payload, dict):
            raise NeteaseApiError("网易云 API 返回格式异常。")

        return payload

    def _upload_request(
        self,
        path: str,
        *,
        params: dict[str, Any],
        files: dict[str, tuple[str, bytes, str]],
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        query = dict(params)
        query.setdefault("timestamp", int(time.time() * 1000))

        cookie = self.config.get_cookie()
        if not cookie:
            raise NeteaseApiError("尚未登录网易云收藏服务。")
        query["cookie"] = cookie

        try:
            response = self.session.post(
                f"{self.config.api_base_url}{path}",
                params=query,
                files=files,
                timeout=timeout,
            )
            response.raise_for_status()
            payload = response.json()
        except requests.RequestException as exc:
            raise NeteaseApiError("歌单封面上传服务暂时不可用。") from exc
        except ValueError as exc:
            raise NeteaseApiError("歌单封面上传服务返回了无效数据。") from exc

        if not isinstance(payload, dict):
            raise NeteaseApiError("网易云封面上传返回格式异常。")
        return payload

    def api_online(self) -> bool:
        try:
            self._request("/login/status", timeout=2.0)
            return True
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Login
    # ------------------------------------------------------------------

    def create_qr_login(self) -> dict[str, str]:
        # A newly generated QR code gets a fresh temporary HTTP cookie jar.
        self.session.cookies.clear()

        key_payload = self._request("/login/qr/key")
        key = str((key_payload.get("data") or {}).get("unikey") or "")
        if not key:
            raise NeteaseApiError("二维码 Key 获取失败。")

        qr_payload = self._request(
            "/login/qr/create",
            params={"key": key, "qrimg": "true"},
        )
        data = qr_payload.get("data") or {}

        return {
            "key": key,
            "qrimg": str(data.get("qrimg") or ""),
            "qrurl": str(data.get("qrurl") or ""),
        }

    def check_qr_login(self, key: str) -> dict[str, Any]:
        payload = self._request(
            "/login/qr/check",
            params={"key": key},
        )

        code = int(payload.get("code") or 0)

        if code == 803:
            cookie = str(payload.get("cookie") or "")

            # Some api-enhanced revisions may return some login state only
            # through Set-Cookie. Merge it as a fallback.
            if not cookie:
                cookie = "; ".join(
                    f"{item.name}={item.value}"
                    for item in self.session.cookies
                )

            if not cookie:
                raise NeteaseApiError("扫码成功，但没有获得登录 Cookie。")

            self.config.set_cookie(cookie)

        return payload

    def profile(self) -> dict[str, Any]:
        payload = self._request("/login/status", auth=True)

        data = payload.get("data") or {}
        profile = data.get("profile") or payload.get("profile") or {}

        if not isinstance(profile, dict) or not profile:
            raise NeteaseApiError("登录状态已失效，请重新扫码。")

        return profile

    def user_id(self) -> int:
        profile = self.profile()
        uid = int(profile.get("userId") or 0)
        if uid <= 0:
            raise NeteaseApiError("没有读取到用户 ID。")
        return uid

    # ------------------------------------------------------------------
    # Playlists
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_playlist_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
        """
        Accept multiple response wrappers used by different API revisions.
        """
        possible: list[Any] = [
            payload.get("playlist"),
            payload.get("playlists"),
            payload.get("list"),
            payload.get("items"),
        ]

        data = payload.get("data")
        if isinstance(data, list):
            possible.append(data)
        elif isinstance(data, dict):
            possible.extend(
                [
                    data.get("playlist"),
                    data.get("playlists"),
                    data.get("list"),
                    data.get("items"),
                ]
            )

        for candidate in possible:
            if not isinstance(candidate, list):
                continue

            result = [
                item
                for item in candidate
                if isinstance(item, dict)
            ]
            if result:
                return result

        return []

    @staticmethod
    def _playlist_owner_id(item: dict[str, Any]) -> int | None:
        creator = item.get("creator") or {}

        owner = creator.get("userId")
        if owner is None:
            owner = item.get("userId")

        try:
            return int(owner) if owner is not None else None
        except (TypeError, ValueError):
            return None

    def _normalize_playlists(
        self,
        items: list[dict[str, Any]],
        *,
        uid: int,
        trust_created_endpoint: bool,
    ) -> list[Playlist]:
        result: list[Playlist] = []
        seen: set[int] = set()

        for item in items:
            playlist_id = item.get("id")
            name = item.get("name")

            if playlist_id is None or not name:
                continue

            try:
                pid = int(playlist_id)
            except (TypeError, ValueError):
                continue

            if pid in seen:
                continue

            owner = self._playlist_owner_id(item)

            if owner is not None:
                if owner != uid:
                    continue
            elif not trust_created_endpoint:
                # Generic endpoint with unknown owner is not safe enough to
                # expose as writable.
                continue

            seen.add(pid)

            result.append(
                Playlist(
                    id=pid,
                    name=str(name),
                    track_count=int(item.get("trackCount") or 0),
                )
            )

        return result

    def playlists(self) -> list[Playlist]:
        """
        Load playlists created by the logged-in account.

        Prefer /user/playlist/create, but fall back to /user/playlist because
        the generic endpoint has already been verified to work on the target
        machine. The fallback is strictly filtered by owner UID.
        """
        uid = self.user_id()

        # Preferred dedicated endpoint.
        try:
            created_payload = self._request(
                "/user/playlist/create",
                params={
                    "uid": uid,
                    "limit": 1000,
                    "offset": 0,
                },
                auth=True,
                timeout=6.0,
            )

            created_items = self._extract_playlist_items(created_payload)
            created = self._normalize_playlists(
                created_items,
                uid=uid,
                trust_created_endpoint=True,
            )

            if created:
                return created
        except Exception:
            # Compatibility fallback below.
            pass

        # Proven compatibility endpoint.
        generic_payload = self._request(
            "/user/playlist",
            params={
                "uid": uid,
                "limit": 1000,
                "offset": 0,
            },
            auth=True,
        )

        generic_items = self._extract_playlist_items(generic_payload)
        owned = self._normalize_playlists(
            generic_items,
            uid=uid,
            trust_created_endpoint=False,
        )

        if not owned:
            raise NeteaseApiError(
                "已登录，但没有解析到当前账号自己创建的歌单。"
                "可以尝试重新扫码登录。"
            )

        return owned

    @staticmethod
    def _ensure_success(payload: dict[str, Any], action: str) -> None:
        raw_code = payload.get("code")
        if raw_code is None:
            raise NeteaseApiError(f"{action}失败：网易云没有返回状态码。")
        try:
            code = int(raw_code)
        except (TypeError, ValueError):
            raise NeteaseApiError(f"{action}失败：网易云返回了无效状态码。")
        if code in (0, 200):
            return

        message = str(
            payload.get("message")
            or payload.get("msg")
            or f"code={code}"
        )
        raise NeteaseApiError(f"{action}失败：{message}")

    @staticmethod
    def _prepare_playlist_cover(path: str) -> tuple[bytes, int]:
        source = Path(str(path or "")).expanduser()
        if not source.is_file():
            raise NeteaseApiError("选择的歌单封面文件不存在。")
        if source.stat().st_size > 30 * 1024 * 1024:
            raise NeteaseApiError("歌单封面文件不能超过 30 MB。")

        try:
            from PIL import Image, ImageOps

            with Image.open(source) as opened:
                image = ImageOps.exif_transpose(opened)
                image.load()

            if image.width <= 0 or image.height <= 0:
                raise ValueError("empty image")

            side = min(image.width, image.height)
            left = (image.width - side) // 2
            top = (image.height - side) // 2
            image = image.crop((left, top, left + side, top + side))

            output_size = min(side, 1000)
            if image.size != (output_size, output_size):
                image = image.resize(
                    (output_size, output_size),
                    Image.Resampling.LANCZOS,
                )

            rgba = image.convert("RGBA")
            rgb = Image.new("RGB", rgba.size, "white")
            rgb.paste(rgba, mask=rgba.getchannel("A"))

            output = BytesIO()
            rgb.save(output, format="JPEG", quality=92, optimize=True)
            return output.getvalue(), output_size
        except NeteaseApiError:
            raise
        except Exception as exc:
            raise NeteaseApiError(
                "无法读取这张图片，请选择有效的 JPG、PNG 或 WebP 文件。"
            ) from exc

    def create_playlist(
        self,
        name: str,
        description: str = "",
        cover_path: str = "",
    ) -> dict[str, Any]:
        name = str(name or "").strip()
        description = str(description or "").strip()
        cover_path = str(cover_path or "").strip()

        if not name:
            raise NeteaseApiError("请输入歌单名称。")
        if len(name) > 40:
            raise NeteaseApiError("歌单名称不能超过 40 个字符。")
        if len(description) > 1000:
            raise NeteaseApiError("歌单描述不能超过 1000 个字符。")

        payload = self._request(
            "/playlist/create",
            params={
                "name": name,
                "privacy": 0,
                "type": "NORMAL",
            },
            auth=True,
        )
        self._ensure_success(payload, "创建歌单")

        raw_playlist = payload.get("playlist") or {}
        if not isinstance(raw_playlist, dict):
            raw_playlist = {}
        raw_id = raw_playlist.get("id") or payload.get("id")
        try:
            playlist_id = int(raw_id or 0)
        except (TypeError, ValueError):
            playlist_id = 0
        if playlist_id <= 0:
            raise NeteaseApiError("歌单已提交创建，但网易云没有返回歌单 ID。")

        warnings: list[str] = []

        if description:
            try:
                desc_payload = self._request(
                    "/playlist/desc/update",
                    params={"id": playlist_id, "desc": description},
                    auth=True,
                )
                self._ensure_success(desc_payload, "更新歌单描述")
            except Exception as exc:
                warnings.append(str(exc).strip() or "歌单描述更新失败。")

        if cover_path:
            try:
                image_data, image_size = self._prepare_playlist_cover(cover_path)
                cover_payload = self._upload_request(
                    "/playlist/cover/update",
                    params={
                        "id": playlist_id,
                        "imgSize": image_size,
                        "imgX": 0,
                        "imgY": 0,
                    },
                    files={
                        "imgFile": (
                            "playlist-cover.jpg",
                            image_data,
                            "image/jpeg",
                        )
                    },
                )
                self._ensure_success(cover_payload, "上传歌单封面")
            except Exception as exc:
                warnings.append(str(exc).strip() or "歌单封面上传失败。")

        return {
            "playlist": Playlist(
                id=playlist_id,
                name=str(raw_playlist.get("name") or name),
                track_count=int(raw_playlist.get("trackCount") or 0),
            ),
            "warnings": warnings,
        }

    def _verify_playlist_writable(self, playlist_id: int) -> None:
        """
        Verify playlist ownership immediately before a write operation.
        """
        uid = self.user_id()

        payload = self._request(
            "/playlist/detail",
            params={
                "id": int(playlist_id),
                "s": 0,
            },
            auth=True,
        )

        playlist = payload.get("playlist") or {}
        if not isinstance(playlist, dict) or not playlist:
            raise NeteaseApiError("无法读取目标歌单详情。")

        owner = self._playlist_owner_id(playlist)

        if owner is None:
            raise NeteaseApiError(
                "无法确认该歌单的创建者，为避免误操作，本次未收藏。"
            )

        if owner != uid:
            raise NeteaseApiError(
                "该歌单不是当前登录账号创建的，因此不能向其中添加歌曲。"
            )

    # ------------------------------------------------------------------
    # Songs
    # ------------------------------------------------------------------

    def _search(self, keywords: str) -> list[dict[str, Any]]:
        payload = self._request(
            "/cloudsearch",
            params={
                "keywords": keywords,
                "type": 1,
                "limit": 15,
                "offset": 0,
            },
            auth=True,
        )

        result = payload.get("result") or {}
        songs = result.get("songs") or []

        return [
            item
            for item in songs
            if isinstance(item, dict)
        ]

    def resolve_track_candidate(
        self,
        track: Track,
    ) -> tuple[dict[str, Any], float]:
        """
        Resolve once and keep the winning cloudsearch object.

        The result usually already contains album artwork metadata, so callers
        such as CoverService can skip a separate /song/detail request.
        """
        queries: list[str] = []

        if track.artist:
            queries.append(f"{track.title} {track.artist}")

        queries.append(track.title)

        candidates: list[dict[str, Any]] = []
        seen: set[int] = set()

        for query in queries:
            for song in self._search(query):
                try:
                    song_id = int(song.get("id") or 0)
                except (TypeError, ValueError):
                    continue

                if song_id <= 0 or song_id in seen:
                    continue

                seen.add(song_id)
                if strict_candidate_match(track, song):
                    candidates.append(song)

        best, score = choose_best(track, candidates)

        if best is None:
            raise NeteaseApiError(
                "没有找到标题、完整歌手组合和专辑均一致的网易云歌曲，"
                "已取消收藏。"
            )

        return best, score

    def resolve_track(self, track: Track) -> tuple[int, str, float]:
        best, score = self.resolve_track_candidate(track)

        song_id = int(best["id"])
        label = f"{best.get('name', '')} - {artists_of(best)}".strip(" -")

        return song_id, label, score

    def cover_url_from_song(
        self,
        song: dict[str, Any],
        size: int = 320,
    ) -> str:
        album = song.get("album") or song.get("al") or {}
        if not isinstance(album, dict):
            return ""

        return self.high_resolution_cover_url(
            str(album.get("picUrl") or ""),
            size=size,
        )

    @staticmethod
    def high_resolution_cover_url(url: str, size: int = 512) -> str:
        """
        Ask NetEase's image CDN for an explicit square artwork size.

        Preserve unrelated query parameters, but replace an old low-resolution
        `param=...` request. 512px is intentionally much larger than the UI
        thumbnail so it remains sharp on Windows high-DPI displays.
        """
        raw = str(url or "").strip()
        if not raw:
            return ""

        try:
            parts = urlsplit(raw)
            host = parts.netloc.lower()

            # Only add NetEase's image-resize parameter to its own CDN URLs.
            if "music.126.net" not in host and "music.163.com" not in host:
                return raw

            query = [
                (key, value)
                for key, value in parse_qsl(parts.query, keep_blank_values=True)
                if key.lower() != "param"
            ]
            query.append(("param", f"{int(size)}y{int(size)}"))

            return urlunsplit(
                (
                    parts.scheme,
                    parts.netloc,
                    parts.path,
                    urlencode(query),
                    parts.fragment,
                )
            )
        except Exception:
            return raw

    def song_cover_url(self, song_id: int, size: int = 512) -> str:
        """Return the album artwork URL for a catalog song, if available."""
        try:
            payload = self._request(
                "/song/detail",
                params={"ids": str(int(song_id))},
                auth=False,
                timeout=5.0,
            )
        except Exception:
            return ""

        songs = payload.get("songs") or []
        if not songs or not isinstance(songs[0], dict):
            return ""

        album = songs[0].get("album") or songs[0].get("al") or {}
        if not isinstance(album, dict):
            return ""

        return self.high_resolution_cover_url(
            str(album.get("picUrl") or ""),
            size=size,
        )

    def _song_exists(self, song_id: int) -> bool:
        # A transport/auth failure is not evidence that the song does not
        # exist. Let it abort the write instead of falling back to a guess.
        payload = self._request(
            "/song/detail",
            params={"ids": str(int(song_id))},
            auth=True,
        )

        songs = payload.get("songs") or []

        for song in songs:
            if not isinstance(song, dict):
                continue

            try:
                if int(song.get("id") or 0) == int(song_id):
                    return True
            except (TypeError, ValueError):
                continue

        return False

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def _perform_add(
        self,
        *,
        playlist_id: int,
        song_id: int,
    ) -> dict[str, Any]:
        return self._request(
            "/playlist/tracks",
            params={
                "op": "add",
                "pid": int(playlist_id),
                "tracks": str(int(song_id)),
            },
            auth=True,
        )

    def add_to_playlist(
        self,
        playlist_id: int,
        track: Track,
    ) -> dict[str, Any]:
        self._verify_playlist_writable(playlist_id)

        # Prefer the exact ID from the desktop client only after validating it
        # against the normal song-detail endpoint.
        if track.netease_id and self._song_exists(int(track.netease_id)):
            song_id = int(track.netease_id)
            label = f"{track.title} - {track.artist}".strip(" -")
            score = 1.0
            resolution = "client-id"
        else:
            song_id, label, score = self.resolve_track(track)
            resolution = "search"

        payload = self._perform_add(
            playlist_id=playlist_id,
            song_id=song_id,
        )

        code = int(payload.get("code") or 0)
        message = str(
            payload.get("message")
            or payload.get("msg")
            or ""
        )

        # If the client-provided resourceId exists as a song but NetEase still
        # rejects it as "not found", retry once with a catalog-search ID.
        if (
            code not in (0, 200)
            and resolution == "client-id"
            and "不存在" in message
        ):
            fallback_id, fallback_label, fallback_score = self.resolve_track(track)

            if fallback_id != song_id:
                retry = self._perform_add(
                    playlist_id=playlist_id,
                    song_id=fallback_id,
                )

                retry_code = int(retry.get("code") or 0)

                if retry_code in (0, 200):
                    return {
                        "song_id": fallback_id,
                        "label": fallback_label,
                        "score": fallback_score,
                        "resolution": "search-retry",
                    }

                payload = retry
                code = retry_code
                message = str(
                    retry.get("message")
                    or retry.get("msg")
                    or ""
                )

        if code not in (0, 200):
            if "无权" in message or code in (401, 403):
                raise NeteaseApiError(
                    "网易云拒绝修改这个歌单。"
                    "请确认它是当前登录账号自己创建的歌单；"
                    "如果刚切换过账号，请重新扫码登录。"
                )

            if "不存在" in message:
                raise NeteaseApiError(
                    f"网易云没有接受歌曲「{label}」的 ID（{song_id}）。"
                    "它可能属于云盘、本地或特殊资源，暂时无法通过歌单接口添加。"
                )

            raise NeteaseApiError(
                f"收藏失败：{message or f'code={code}'}"
            )

        return {
            "song_id": song_id,
            "label": label,
            "score": score,
            "resolution": resolution,
        }
