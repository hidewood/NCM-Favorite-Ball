from __future__ import annotations

import unittest
from unittest import mock

from app import cloudmusic_control


class PlayerStateTests(unittest.TestCase):
    def test_reads_and_normalizes_player_state(self):
        payload = {
            "songId": 123456,
            "position": 48.6,
            "duration": 240.2,
            "volume": 0.376,
            "playingState": 2,
        }
        with (
            mock.patch.object(cloudmusic_control, "_ensure_runtime"),
            mock.patch.object(
                cloudmusic_control,
                "_evaluate",
                return_value=payload,
            ),
        ):
            state = cloudmusic_control.read_player_state(9223)

        self.assertEqual(state.song_id, 123456)
        self.assertEqual(state.position_seconds, 48.6)
        self.assertEqual(state.duration_seconds, 240.2)
        self.assertEqual(state.volume_percent, 38)
        self.assertTrue(state.is_playing)

    def test_position_is_clamped_to_duration(self):
        with (
            mock.patch.object(cloudmusic_control, "_ensure_runtime"),
            mock.patch.object(
                cloudmusic_control,
                "_evaluate",
                return_value={
                    "songId": 9,
                    "position": 300,
                    "duration": 120,
                    "volume": 1.4,
                    "playingState": 1,
                },
            ),
        ):
            state = cloudmusic_control.read_player_state()

        self.assertEqual(state.position_seconds, 120)
        self.assertEqual(state.volume_percent, 100)
        self.assertFalse(state.is_playing)

    def test_missing_progress_disables_controls(self):
        with (
            mock.patch.object(cloudmusic_control, "_ensure_runtime"),
            mock.patch.object(
                cloudmusic_control,
                "_evaluate",
                return_value={
                    "songId": 9,
                    "position": None,
                    "duration": 120,
                    "volume": 0.5,
                    "playingState": 2,
                },
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "实时播放进度"):
                cloudmusic_control.read_player_state()


class PlayerActionTests(unittest.TestCase):
    def _capture_action(self, callback):
        expressions: list[str] = []

        def evaluate(_port: int, expression: str):
            expressions.append(expression)
            return {"__ok": True, "songId": 7654321}

        with (
            mock.patch.object(cloudmusic_control, "_ensure_runtime"),
            mock.patch.object(cloudmusic_control, "_evaluate", side_effect=evaluate),
        ):
            callback()
        self.assertEqual(len(expressions), 1)
        return expressions[0]

    def test_volume_targets_cloudmusic_internal_volume(self):
        expression = self._capture_action(
            lambda: cloudmusic_control.set_player_volume(
                9223,
                37,
                7654321,
            )
        )
        self.assertIn('const actionName = "setVolume"', expression)
        self.assertIn('const payload = {"volume":0.37}', expression)
        self.assertIn("const expectedSongId = 7654321", expression)

    def test_volume_is_clamped(self):
        expression = self._capture_action(
            lambda: cloudmusic_control.set_player_volume(
                9223,
                180,
                7654321,
            )
        )
        self.assertIn('const payload = {"volume":1.0}', expression)

    def test_seek_uses_seconds_and_expected_song(self):
        expression = self._capture_action(
            lambda: cloudmusic_control.seek_player(
                9223,
                91.25,
                7654321,
            )
        )
        self.assertIn('const actionName = "setPlayingPosition"', expression)
        self.assertIn('const payload = {"duration":91.25}', expression)
        self.assertIn("const expectedSongId = 7654321", expression)

    def test_song_change_aborts_action(self):
        with (
            mock.patch.object(cloudmusic_control, "_ensure_runtime"),
            mock.patch.object(
                cloudmusic_control,
                "_evaluate",
                return_value={"__error": "SONG_CHANGED", "songId": 2},
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "歌曲已经切换"):
                cloudmusic_control.seek_player(9223, 10, 1)

    def test_action_requires_exact_song_id(self):
        with self.assertRaisesRegex(RuntimeError, "精确 ID"):
            cloudmusic_control.set_player_volume(9223, 20, 0)


if __name__ == "__main__":
    unittest.main()
