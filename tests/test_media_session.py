from __future__ import annotations

import unittest
from unittest import mock

from app import media_session
from app.models import Track


class FakeProperties:
    def __init__(self, title: str, artist: str, album: str = "") -> None:
        self.title = title
        self.artist = artist
        self.album_title = album
        self.thumbnail = object()


class FakeSession:
    def __init__(self, source: str, properties: FakeProperties) -> None:
        self.source_app_user_model_id = source
        self.properties = properties

    async def try_get_media_properties_async(self):
        return self.properties


class WindowsMediaTrackTests(unittest.IsolatedAsyncioTestCase):
    async def test_thumbnail_is_read_from_winrt_stream(self):
        from winrt.windows.storage.streams import (
            DataWriter,
            InMemoryRandomAccessStream,
        )

        expected = b"real-winrt-thumbnail-bytes"
        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream.get_output_stream_at(0))
        try:
            writer.write_bytes(expected)
            await writer.store_async()
            writer.detach_stream()
        finally:
            writer.close()

        class Thumbnail:
            async def open_read_async(self):
                stream.seek(0)
                return stream

        properties = mock.Mock(thumbnail=Thumbnail())
        self.assertEqual(
            await media_session._thumbnail_bytes(properties),
            expected,
        )

    async def test_matching_netease_session_enriches_window_track(self):
        session = FakeSession(
            "cloudmusic.exe",
            FakeProperties("Lost Myself", "SYML / Guy Garvey", "Lost Myself"),
        )
        reference = Track("Lost Myself", "SYML/Guy Garvey")

        with (
            mock.patch.object(
                media_session,
                "_manager_and_candidates",
                mock.AsyncMock(return_value=(object(), [session])),
            ),
            mock.patch.object(
                media_session,
                "_thumbnail_bytes",
                mock.AsyncMock(return_value=b"direct-cover"),
            ),
        ):
            track = await media_session._windows_media_track_async(reference)

        self.assertEqual(track.album, "Lost Myself")
        self.assertEqual(track.cover_data, b"direct-cover")
        self.assertEqual(track.source, "netease-windows-media")

    async def test_unrelated_media_session_is_not_selected(self):
        session = FakeSession(
            "spotify.exe",
            FakeProperties("Lost Myself", "SYML / Guy Garvey", "Wrong"),
        )
        with mock.patch.object(
            media_session,
            "_manager_and_candidates",
            mock.AsyncMock(return_value=(object(), [session])),
        ):
            with self.assertRaisesRegex(RuntimeError, "匹配的网易云"):
                await media_session._windows_media_track_async(
                    Track("Lost Myself", "SYML/Guy Garvey")
                )

    async def test_different_netease_song_is_not_used(self):
        session = FakeSession(
            "cloudmusic.exe",
            FakeProperties("Another Song", "Another Artist", "Wrong"),
        )
        with mock.patch.object(
            media_session,
            "_manager_and_candidates",
            mock.AsyncMock(return_value=(object(), [session])),
        ):
            with self.assertRaisesRegex(RuntimeError, "匹配的网易云"):
                await media_session._windows_media_track_async(
                    Track("Lost Myself", "SYML/Guy Garvey")
                )

    async def test_session_without_artist_does_not_override_known_artist(self):
        session = FakeSession(
            "cloudmusic.exe",
            FakeProperties("Lost Myself", "", "Unknown Release"),
        )
        with mock.patch.object(
            media_session,
            "_manager_and_candidates",
            mock.AsyncMock(return_value=(object(), [session])),
        ):
            with self.assertRaisesRegex(RuntimeError, "匹配的网易云"):
                await media_session._windows_media_track_async(
                    Track("Lost Myself", "SYML/Guy Garvey")
                )


class NowPlayingFallbackTests(unittest.TestCase):
    def test_window_track_survives_when_media_session_is_unavailable(self):
        window_track = Track(
            "Apocalypse",
            "Cigarettes After Sex",
            source="netease-window-title",
        )
        config = mock.Mock(cdp_port=9223)

        with (
            mock.patch.object(media_session, "cdp_port_open", return_value=False),
            mock.patch.object(
                media_session,
                "read_current_track_from_title",
                return_value=window_track,
            ),
            mock.patch.object(
                media_session,
                "_windows_media_track_async",
                mock.AsyncMock(side_effect=RuntimeError("unavailable")),
            ),
        ):
            result = media_session.get_now_playing(config)

        self.assertIs(result, window_track)


if __name__ == "__main__":
    unittest.main()
