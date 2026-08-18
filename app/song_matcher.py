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
