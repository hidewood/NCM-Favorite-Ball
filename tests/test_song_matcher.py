from __future__ import annotations

import unittest
from unittest import mock

from app.models import Track
from app.netease_api import NeteaseApi, NeteaseApiError
from app.song_matcher import choose_best, strict_candidate_match


class SongMatcherTests(unittest.TestCase):
    def test_exact_match_wins(self):
        track = Track("Apocalypse", "Cigarettes After Sex")
        songs = [
            {"id": 1, "name": "Apocalypse (Live)", "ar": [{"name": "Other"}]},
            {"id": 2, "name": "Apocalypse", "ar": [{"name": "Cigarettes After Sex"}]},
        ]
        best, score = choose_best(track, songs)
        self.assertEqual(best["id"], 2)
        self.assertGreater(score, 0.9)

    def test_same_title_with_wrong_artist_is_not_strict_match(self):
        track = Track("Hello", "Artist A")
        song = {
            "id": 1,
            "name": "Hello",
            "ar": [{"name": "Completely Different"}],
        }
        self.assertFalse(strict_candidate_match(track, song))

        api = NeteaseApi(mock.Mock())
        self.addCleanup(api.session.close)
        api._search = mock.Mock(return_value=[song])
        with self.assertRaisesRegex(NeteaseApiError, "完整歌手组合"):
            api.resolve_track_candidate(track)

    def test_album_is_required_when_current_track_has_album(self):
        track = Track("Hello", "Artist A", album="Correct Album")
        song = {
            "id": 1,
            "name": "Hello",
            "ar": [{"name": "Artist A"}],
            "al": {"name": "Other Album"},
        }
        self.assertFalse(strict_candidate_match(track, song))

    def test_exact_id_network_failure_never_falls_back_to_search_write(self):
        api = NeteaseApi(mock.Mock())
        self.addCleanup(api.session.close)
        api._verify_playlist_writable = mock.Mock()
        api._request = mock.Mock(side_effect=NeteaseApiError("服务未就绪"))
        api.resolve_track = mock.Mock()

        with self.assertRaisesRegex(NeteaseApiError, "服务未就绪"):
            api.add_to_playlist(
                10,
                Track("Hello", "Artist A", netease_id=123),
            )

        api.resolve_track.assert_not_called()


if __name__ == "__main__":
    unittest.main()
