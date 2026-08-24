from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
from io import BytesIO
import mimetypes
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from threading import Lock

import requests
from PIL import Image
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import DATA_DIR
from .models import Track
from .netease_api import NeteaseApi
from .song_matcher import artist_signature, artists_of, normalize_loose


class _AmbiguousCoverError(RuntimeError):
    pass


class _CoverSearchError(RuntimeError):
    pass


@dataclass(frozen=True)
class _CoverResolution:
    url: str
    cache_key: str
    source: str
    song_id: int | None = None


@dataclass(frozen=True)
class _CoverFetchResult:
    data: bytes = b""
    status: str = "not-found"
    message: str = ""

    def as_dict(self) -> dict:
        return {
            "data": self.data,
            "status": self.status,
            "message": self.message,
        }


class CoverService:
    COVER_SIZE = 640
    MEMORY_ITEMS = 24
    DISK_ITEMS = 160
    DISK_BYTES = 128 * 1024 * 1024

    def __init__(self, api: NeteaseApi, *, cache_dir: Path | None = None) -> None:
        self.api = api
        self.cache_dir = Path(cache_dir) if cache_dir is not None else DATA_DIR / "covers"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._maintain_disk_cache()

        # Persistent CDN connection pool.
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://music.163.com/",
            }
        )
        retry = Retry(
            total=1,
            connect=1,
            read=1,
            status=1,
            backoff_factor=0.25,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)

        self._memory: OrderedDict[str, bytes] = OrderedDict()
        self._memory_lock = Lock()

    def _maintain_disk_cache(self) -> None:
        # v5 files are never read by this version, so retaining them only
        # consumes disk space. User-downloaded artwork lives elsewhere.
        for path in self.cache_dir.glob("*_original_v5.img"):
            try:
                path.unlink()
            except OSError:
                pass

        candidates: list[tuple[float, int, Path]] = []
        for path in self.cache_dir.glob("*_original_v6.img"):
            try:
                stat = path.stat()
                candidates.append((stat.st_mtime, stat.st_size, path))
            except OSError:
                continue

        kept_items = 0
        kept_bytes = 0
        for _mtime, size, path in sorted(candidates, reverse=True):
            keep = (
                kept_items < self.DISK_ITEMS
                and kept_bytes + max(0, size) <= self.DISK_BYTES
            )
            if keep:
                kept_items += 1
                kept_bytes += max(0, size)
                continue
            try:
                path.unlink()
            except OSError:
                pass

    @staticmethod
    def _cache_key(song_id: int | None, url: str) -> str:
        if song_id:
            return f"id:{int(song_id)}"

        identity = CoverService._cover_identity(url) or str(url or "")
        digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:20]
        return f"url:{digest}"

    def _cache_path(self, resolution: _CoverResolution):
        return self._cache_path_for_key(resolution.cache_key)

    def _cache_path_for_key(self, cache_key: str):
        key = cache_key.replace(":", "_")
        return self.cache_dir / f"{key}_original_v6.img"

    def _memory_get(self, key: str) -> bytes:
        with self._memory_lock:
            data = self._memory.get(key)
            if data is None:
                return b""
            self._memory.move_to_end(key)
            return data

    def _memory_put(self, key: str, data: bytes) -> None:
        if not data:
            return

        with self._memory_lock:
            self._memory[key] = data
            self._memory.move_to_end(key)

            while len(self._memory) > self.MEMORY_ITEMS:
                self._memory.popitem(last=False)

    def _memory_drop(self, key: str) -> None:
        with self._memory_lock:
            self._memory.pop(key, None)

    @staticmethod
    def _valid_image_data(
        data: bytes,
        max_bytes: int = 20 * 1024 * 1024,
    ) -> bool:
        if not data or len(data) > max_bytes:
            return False
        try:
            with Image.open(BytesIO(data)) as image:
                image.verify()
            return True
        except Exception:
            return False

    def _cached_data(self, key: str) -> bytes:
        data = self._memory_get(key)
        if data:
            if self._valid_image_data(data):
                return data
            self._memory_drop(key)

        path = self._cache_path_for_key(key)
        try:
            if path.is_file() and path.stat().st_size > 0:
                data = path.read_bytes()
                if self._valid_image_data(data):
                    self._memory_put(key, data)
                    return data
        except OSError:
            pass
        return b""

    @staticmethod
    def _original_netease_url(url: str) -> str:
        raw = str(url or "").strip()
        if not raw:
            return ""

        try:
            parts = urlsplit(raw)
            host = str(parts.hostname or "").lower().rstrip(".")

            if parts.scheme.lower() not in {"http", "https"}:
                return ""
            if not (
                host == "music.126.net"
                or host.endswith(".music.126.net")
                or host == "music.163.com"
                or host.endswith(".music.163.com")
            ):
                return ""

            query = [
                (key, value)
                for key, value in parse_qsl(
                    parts.query,
                    keep_blank_values=True,
                )
                if key.lower() != "param"
            ]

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
            return ""

    @staticmethod
    def _cover_identity(url: str) -> str:
        normalized = CoverService._original_netease_url(url)
        if not normalized:
            return ""
        try:
            parts = urlsplit(normalized)
            query = urlencode(sorted(parse_qsl(parts.query, keep_blank_values=True)))
            return urlunsplit(("", "", parts.path, query, ""))
        except Exception:
            return ""

    @staticmethod
    def _candidate_album(song: dict) -> str:
        album = song.get("album") or song.get("al") or {}
        if not isinstance(album, dict):
            return ""
        return str(album.get("name") or "").strip()

    @staticmethod
    def _candidate_cover(song: dict) -> str:
        album = song.get("album") or song.get("al") or {}
        if not isinstance(album, dict):
            return ""
        return str(album.get("picUrl") or "").strip()

    def _strict_search_cover(self, track: Track) -> _CoverResolution | None:
        try:
            exact_song_id = int(track.netease_id) if track.netease_id else None
        except (TypeError, ValueError):
            exact_song_id = None

        queries = []
        if track.artist:
            queries.append(f"{track.title} {track.artist}")
        queries.append(track.title)

        candidates: list[dict] = []
        seen_ids: set[int] = set()
        search_succeeded = False
        last_error: Exception | None = None
        for query in queries:
            try:
                songs = self.api._search(query)
                search_succeeded = True
            except Exception as exc:
                last_error = exc
                continue

            for song in songs:
                try:
                    song_id = int(song.get("id") or 0)
                except (TypeError, ValueError):
                    continue
                if song_id <= 0 or song_id in seen_ids:
                    continue
                seen_ids.add(song_id)

                # If the client supplied an exact ID but /song/detail was
                # temporarily unavailable, search may still return that exact
                # release. Never substitute another release for a known ID.
                if exact_song_id is not None and song_id != exact_song_id:
                    continue

                if normalize_loose(str(song.get("name") or "")) != normalize_loose(track.title):
                    continue
                if (
                    track.artist
                    and artist_signature(artists_of(song))
                    != artist_signature(track.artist)
                ):
                    continue
                if track.album and normalize_loose(self._candidate_album(song)) != normalize_loose(track.album):
                    continue

                url = self._original_netease_url(self._candidate_cover(song))
                if not url:
                    continue

                item = dict(song)
                item["__cover_url"] = url
                candidates.append(item)

        if not candidates:
            if not search_succeeded and last_error is not None:
                raise _CoverSearchError(
                    f"网易云歌曲搜索失败：{last_error}"
                ) from last_error
            return None

        identities = {
            self._cover_identity(str(item["__cover_url"]))
            for item in candidates
        }
        if len(identities) > 1:
            raise _AmbiguousCoverError(
                "找到多个同名同歌手的网易云发行版本，无法可靠确定当前封面。"
            )

        selected = candidates[0]
        song_id = int(selected.get("id") or 0)
        url = str(selected["__cover_url"])
        return _CoverResolution(
            url=url,
            cache_key=self._cache_key(song_id, url),
            source="netease-search",
            song_id=song_id,
        )

    def _resolve_cover(self, track: Track) -> _CoverResolution | None:
        if track.cover_url:
            url = self._original_netease_url(track.cover_url)
            if url:
                song_id = int(track.netease_id) if track.netease_id else None
                return _CoverResolution(
                    url=url,
                    cache_key=self._cache_key(song_id, url),
                    source="netease-client",
                    song_id=song_id,
                )

        if track.netease_id:
            try:
                song_id = int(track.netease_id)
                url = self._original_netease_url(
                    self.api.song_cover_url(
                        song_id,
                        size=self.COVER_SIZE,
                    )
                )
                if url:
                    return _CoverResolution(
                        url=url,
                        cache_key=self._cache_key(song_id, url),
                        source="netease-song-detail",
                        song_id=song_id,
                    )
            except Exception:
                pass

        if track.title:
            return self._strict_search_cover(track)

        return None

    @staticmethod
    def _extension_for_response(
        url: str,
        content_type: str,
    ) -> str:
        mime = str(content_type or "").split(";", 1)[0].strip().lower()

        mime_map = {
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
            "image/gif": ".gif",
            "image/bmp": ".bmp",
            "image/tiff": ".tiff",
            "image/avif": ".avif",
        }

        if mime in mime_map:
            return mime_map[mime]

        try:
            suffix = PurePosixPath(urlsplit(url).path).suffix.lower()
            if suffix in {
                ".jpg", ".jpeg", ".png", ".webp",
                ".gif", ".bmp", ".tif", ".tiff", ".avif",
            }:
                return ".jpg" if suffix == ".jpeg" else suffix
        except Exception:
            pass

        guessed = mimetypes.guess_extension(mime) if mime else None
        if guessed:
            return ".jpg" if guessed == ".jpe" else guessed

        return ".img"

    def download_original_to_path(
        self,
        track: Track,
        target_path: str,
    ) -> dict:
        """
        Worker-safe operation: network + file I/O only.
        No Qt widgets, no QFileDialog, no cross-thread image-object handoff.
        """
        result = self.fetch_original(track)

        data = result.get("data")
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise RuntimeError("原始封面文件为空。")

        extension = str(
            result.get("extension") or ".img"
        )
        if not extension.startswith("."):
            extension = "." + extension

        target = Path(str(target_path))

        # If the user did not type a suffix, preserve the source format.
        if not target.suffix:
            target = target.with_suffix(extension)

        try:
            target.parent.mkdir(
                parents=True,
                exist_ok=True,
            )
            target.write_bytes(bytes(data))
        except OSError as exc:
            raise RuntimeError(
                f"保存封面失败：{exc}"
            ) from exc

        return {
            "path": str(target),
            "filename": target.name,
            "extension": extension,
            "content_type": str(
                result.get("content_type") or ""
            ),
            "source_url": str(
                result.get("source_url") or ""
            ),
        }

    @staticmethod
    def _safe_download_name(text: str) -> str:
        value = str(text or '').strip()
        for char in '<>:"/\\|?*':
            value = value.replace(char, '_')
        value = value.rstrip(' .')
        return value or 'cover'

    def save_original_download(self, track: Track) -> dict:
        result = self.fetch_original(track)
        data = result.get('data')
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise RuntimeError('原始封面文件为空。')

        extension = str(result.get('extension') or '.img')
        if not extension.startswith('.'):
            extension = '.' + extension

        title = self._safe_download_name(track.title)
        artist = self._safe_download_name(track.artist)
        basename = f'{title} - {artist}' if artist else title

        target_dir = DATA_DIR / 'downloaded_covers'
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f'{basename}{extension}'

        if target.exists():
            for index in range(2, 1000):
                candidate = target_dir / f'{basename} ({index}){extension}'
                if not candidate.exists():
                    target = candidate
                    break

        try:
            target.write_bytes(bytes(data))
        except OSError as exc:
            raise RuntimeError(f'保存封面失败：{exc}') from exc

        return {
            'path': str(target),
            'filename': target.name,
            'relative_path': str(Path('data') / 'downloaded_covers' / target.name),
            'extension': extension,
            'content_type': str(result.get('content_type') or ''),
            'source_url': str(result.get('source_url') or ''),
        }

    def fetch_original(self, track: Track) -> dict:
        resolution = self._resolve_cover(track)
        if resolution is None:
            raise RuntimeError("没有找到可可靠确认的当前歌曲封面。")

        try:
            response = self.session.get(
                resolution.url,
                timeout=12.0,
                stream=False,
            )
            response.raise_for_status()
        except Exception as exc:
            raise RuntimeError(
                f"下载原始封面失败：{exc}"
            ) from exc

        data = bytes(response.content or b"")
        if not data:
            raise RuntimeError("网易云返回了空的封面文件。")

        if len(data) > 40 * 1024 * 1024:
            raise RuntimeError("原始封面文件过大，已取消下载。")

        if not self._valid_image_data(data, max_bytes=40 * 1024 * 1024):
            raise RuntimeError("网易云返回的内容不是有效图片。")

        source_url = self._original_netease_url(
            response.url or resolution.url
        )
        if not source_url:
            raise RuntimeError("封面下载被重定向到了非网易云图片地址。")

        content_type = str(
            response.headers.get("Content-Type") or ""
        )
        extension = self._extension_for_response(
            source_url,
            content_type,
        )

        return {
            "data": data,
            "extension": extension,
            "content_type": content_type,
            "source_url": source_url,
            "source": resolution.source,
            "song_id": resolution.song_id,
        }

    def fetch_result(self, track: Track) -> dict:
        """
        Fetch the source artwork itself for UI display.

        Do not append NetEase's ?param=WxH processing query. That query can crop
        non-square artwork. Keep the complete source image and let Qt scale it.
        """
        client_data = bytes(track.cover_data or b"")
        if (
            track.source.startswith("netease-")
            and self._valid_image_data(client_data)
        ):
            return _CoverFetchResult(
                data=client_data,
                status="client-thumbnail",
            ).as_dict()

        if track.netease_id:
            try:
                exact_key = self._cache_key(int(track.netease_id), "")
                data = self._cached_data(exact_key)
                if data:
                    return _CoverFetchResult(
                        data=data,
                        status="cache",
                    ).as_dict()
            except (TypeError, ValueError):
                pass

        try:
            resolution = self._resolve_cover(track)
        except _AmbiguousCoverError as exc:
            return _CoverFetchResult(
                status="ambiguous",
                message=str(exc),
            ).as_dict()
        except _CoverSearchError as exc:
            return _CoverFetchResult(
                status="search-error",
                message=str(exc),
            ).as_dict()

        if resolution is None:
            return _CoverFetchResult(
                status="not-found",
                message="没有找到可可靠确认的当前歌曲封面。",
            ).as_dict()

        key = resolution.cache_key

        data = self._cached_data(key)
        if data:
            return _CoverFetchResult(
                data=data,
                status="cache",
            ).as_dict()

        try:
            response = self.session.get(
                resolution.url,
                timeout=6.0,
                stream=False,
            )
            response.raise_for_status()
            if not self._original_netease_url(
                response.url or resolution.url
            ):
                return _CoverFetchResult(
                    status="untrusted-redirect",
                    message="封面下载被重定向到了非网易云图片地址。",
                ).as_dict()
            data = bytes(response.content or b"")
        except Exception as exc:
            return _CoverFetchResult(
                status="download-error",
                message=f"封面下载失败：{exc}",
            ).as_dict()

        if not self._valid_image_data(data):
            return _CoverFetchResult(
                status="invalid-image",
                message="网易云返回的封面不是有效图片。",
            ).as_dict()

        self._memory_put(key, data)

        path = self._cache_path(resolution)
        try:
            path.write_bytes(data)
        except OSError:
            pass

        return _CoverFetchResult(
            data=data,
            status=resolution.source,
        ).as_dict()

    def fetch(self, track: Track) -> bytes:
        result = self.fetch_result(track)
        data = result.get("data") if isinstance(result, dict) else b""
        return bytes(data) if isinstance(data, (bytes, bytearray)) else b""
