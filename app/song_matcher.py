from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from .models import Track


_BRACKET_RE = re.compile(r"[\(\（\[\【].*?[\)\）\]\】]")
_SPACE_RE = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _SPACE_RE.sub(
        " ",
        unicodedata.normalize("NFKC", text or "").lower().strip(),
    )


def normalize_loose(text: str) -> str:
    text = _BRACKET_RE.sub("", normalize(text))
    text = re.sub(r"[-–—_/·•]", " ", text)
    return _SPACE_RE.sub(" ", text).strip()


def similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def artists_of(song: dict[str, Any]) -> str:
    artists = song.get("ar") or song.get("artists") or []
    return " / ".join(
        str(a.get("name"))
        for a in artists
        if isinstance(a, dict) and a.get("name")
    )


def artist_signature(value: str) -> tuple[str, ...]:
    text = str(value or "")
    text = re.sub(
        r"\b(?:feat(?:uring)?|ft)\.?",
        "/",
        text,
        flags=re.IGNORECASE,
    )
    parts = re.split(r"[/、,，;&；]+", text)
    normalized = [normalize_loose(part) for part in parts]
    return tuple(sorted(part for part in normalized if part))


def strict_candidate_match(track: Track, song: dict[str, Any]) -> bool:
    if normalize(track.title) != normalize(str(song.get("name") or "")):
        return False

    if not track.artist:
        return False
    if artist_signature(track.artist) != artist_signature(artists_of(song)):
        return False

    if track.album:
        album = song.get("album") or song.get("al") or {}
        if not isinstance(album, dict):
            return False
        if normalize(track.album) != normalize(str(album.get("name") or "")):
            return False

    return True


def score_candidate(track: Track, song: dict[str, Any]) -> float:
    title_score = max(
        similarity(normalize(track.title), normalize(str(song.get("name") or ""))),
        similarity(normalize_loose(track.title), normalize_loose(str(song.get("name") or ""))),
    )
    artist_score = similarity(
        normalize_loose(track.artist),
        normalize_loose(artists_of(song)),
    ) if track.artist else 0.0

    return min(1.0, title_score * 0.80 + artist_score * 0.20)


def choose_best(track: Track, songs: list[dict[str, Any]]):
    best = None
    score = 0.0
    for song in songs:
        current = score_candidate(track, song)
        if current > score:
            best, score = song, current
    return best, score
