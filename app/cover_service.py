from __future__ import annotations

from collections import OrderedDict
import hashlib
from threading import Lock

import requests

from .config import DATA_DIR
from .models import Track
from .netease_api import NeteaseApi


class CoverService:
    COVER_SIZE = 320
    MEMORY_ITEMS = 24

    def __init__(self, api: NeteaseApi) -> None:
        self.api = api
        self.cache_dir = DATA_DIR / "covers"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        # Persistent CDN connection pool.
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://music.163.com/",
            }
        )

        self._memory: OrderedDict[str, bytes] = OrderedDict()
        self._memory_lock = Lock()

    @staticmethod
    def _key(track: Track) -> str:
        if track.netease_id:
            return f"id:{int(track.netease_id)}"

        return "text:" + hashlib.sha1(
            f"{track.title}|{track.artist}".encode("utf-8")
        ).hexdigest()[:20]

    def _cache_path(self, track: Track):
        key = self._key(track).replace(":", "_")
        return self.cache_dir / f"{key}_hq320_v3.img"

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

    def fetch(self, track: Track) -> bytes:
        key = self._key(track)

        data = self._memory_get(key)
        if data:
            return data

        path = self._cache_path(track)
        try:
            if path.is_file() and path.stat().st_size > 0:
                data = path.read_bytes()
                self._memory_put(key, data)
                return data
        except OSError:
            pass

        url = ""

        # CDP mode often provides artwork already. Upgrade the same CDN URL
        # rather than doing another metadata request.
        if track.cover_url:
            url = self.api.high_resolution_cover_url(
                track.cover_url,
                size=self.COVER_SIZE,
            ).strip()

        if not url and track.netease_id:
            url = self.api.song_cover_url(
                int(track.netease_id),
                size=self.COVER_SIZE,
            ).strip()

        # Normal-window-title mode: cloudsearch's best match typically already
        # contains al.picUrl / album.picUrl, so skip /song/detail.
        if not url and track.title:
            try:
                best, _ = self.api.resolve_track_candidate(track)
                url = self.api.cover_url_from_song(
                    best,
                    size=self.COVER_SIZE,
                ).strip()

                if not url:
                    song_id = int(best.get("id") or 0)
                    if song_id > 0:
                        url = self.api.song_cover_url(
                            song_id,
                            size=self.COVER_SIZE,
                        ).strip()
            except Exception:
                url = ""

        if not url:
            return b""

        try:
            response = self.session.get(url, timeout=4.0)
            response.raise_for_status()
            data = response.content
        except Exception:
            return b""

        if not data or len(data) > 8 * 1024 * 1024:
            return b""

        self._memory_put(key, data)

        try:
            path.write_bytes(data)
        except OSError:
            pass

        return data
