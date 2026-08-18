from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    title: str
    artist: str = ""
    album: str = ""
    source: str = ""
    netease_id: int | None = None
    cover_url: str = ""


@dataclass(frozen=True)
class Playlist:
    id: int
    name: str
    track_count: int = 0
