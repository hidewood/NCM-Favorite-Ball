from __future__ import annotations

import unittest
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from PIL import Image

from app.cover_service import CoverService, _AmbiguousCoverError
from app.models import Track


URL_A = "https://p1.music.126.net/a/cover-a.jpg"
URL_B = "https://p2.music.126.net/b/cover-b.jpg"
URL_A_ALIAS = "https://p4.music.126.net/a/cover-a.jpg?param=640y640"


def image_bytes(color=(200, 40, 40)) -> bytes:
    output = BytesIO()
    Image.new("RGB", (3, 2), color).save(output, format="PNG")
    return output.getvalue()


VALID_IMAGE = image_bytes()
TEST_TEMP_ROOT = Path(__file__).resolve().parent / ".tmp"
TEST_TEMP_ROOT.mkdir(exist_ok=True)


def song(song_id: int, *, album: str, url: str) -> dict:
    return {
        "id": song_id,
        "name": "Lost Myself",
        "ar": [{"name": "SYML"}, {"name": "Guy Garvey"}],
        "al": {"name": album, "picUrl": url},
    }


class FakeApi:
    def __init__(self, songs=None, detail_url="", *, search_error=None, detail_error=None) -> None:
        self.songs = list(songs or [])
        self.detail_url = detail_url
        self.search_error = search_error
        self.detail_error = detail_error
        self.search_calls = 0
        self.detail_calls = 0

    def _search(self, query: str):
        self.search_calls += 1
        if self.search_error is not None:
            raise self.search_error
        return list(self.songs)

    def song_cover_url(self, song_id: int, size: int = 512) -> str:
        self.detail_calls += 1
        if self.detail_error is not None:
            raise self.detail_error
        return self.detail_url


class FakeResponse:
    def __init__(self, data: bytes, url: str) -> None:
        self.content = data
        self.url = url
        self.headers = {"Content-Type": "image/jpeg"}

    def raise_for_status(self) -> None:
        return None


class FakeSession:
    def __init__(self, data: bytes, url: str, *, error=None) -> None:
        self.data = data
        self.url = url
        self.error = error
        self.calls = 0

    def get(self, url: str, **kwargs):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return FakeResponse(self.data, self.url or url)


class CoverResolutionTests(unittest.TestCase):
    def make_service(self, api: FakeApi) -> CoverService:
        temp_dir = TemporaryDirectory(dir=TEST_TEMP_ROOT)
        self.addCleanup(temp_dir.cleanup)
        service = CoverService(api, cache_dir=Path(temp_dir.name))
        self.addCleanup(service.session.close)
        return service

    def test_cache_maintenance_removes_v5_and_oldest_excess_v6(self):
        temp_dir = TemporaryDirectory(dir=TEST_TEMP_ROOT)
        self.addCleanup(temp_dir.cleanup)
        cache_dir = Path(temp_dir.name)
        legacy = cache_dir / "legacy_original_v5.img"
        legacy.write_bytes(b"legacy")

        paths = []
        for index in range(3):
            path = cache_dir / f"id_{index}_original_v6.img"
            path.write_bytes(b"cache")
            os.utime(path, (100 + index, 100 + index))
            paths.append(path)

        with (
            mock.patch.object(CoverService, "DISK_ITEMS", 2),
            mock.patch.object(CoverService, "DISK_BYTES", 1024),
        ):
            service = CoverService(FakeApi(), cache_dir=cache_dir)
        self.addCleanup(service.session.close)

        self.assertFalse(legacy.exists())
        self.assertFalse(paths[0].exists())
        self.assertTrue(paths[1].exists())
        self.assertTrue(paths[2].exists())

    def test_client_cover_is_first_priority(self):
        api = FakeApi(detail_url=URL_B)
        service = self.make_service(api)
        result = service._resolve_cover(
            Track("Lost Myself", "SYML/Guy Garvey", netease_id=7, cover_url=URL_A)
        )
        self.assertEqual(result.url, URL_A)
        self.assertEqual(result.source, "netease-client")
        self.assertEqual(api.detail_calls, 0)
        self.assertEqual(api.search_calls, 0)

    def test_client_thumbnail_bytes_precede_search(self):
        api = FakeApi(
            [
                song(1, album="Edition A", url=URL_A),
                song(2, album="Edition B", url=URL_B),
            ]
        )
        service = self.make_service(api)
        track = Track(
            "Lost Myself",
            "SYML/Guy Garvey",
            source="netease-windows-media",
            cover_data=VALID_IMAGE,
        )

        self.assertEqual(service.fetch(track), VALID_IMAGE)
        self.assertEqual(api.search_calls, 0)

    def test_exact_song_id_precedes_search(self):
        api = FakeApi([song(1, album="Wrong", url=URL_A)], detail_url=URL_B)
        service = self.make_service(api)
        result = service._resolve_cover(
            Track("Lost Myself", "SYML/Guy Garvey", netease_id=1971033897)
        )
        self.assertEqual(result.url, URL_B)
        self.assertEqual(result.cache_key, "id:1971033897")
        self.assertEqual(result.source, "netease-song-detail")
        self.assertEqual(api.search_calls, 0)

    def test_unique_exact_search_match_is_accepted(self):
        api = FakeApi([song(1971033897, album="Lost Myself", url=URL_A)])
        result = self.make_service(api)._resolve_cover(
            Track("Lost Myself", "SYML/Guy Garvey")
        )
        self.assertEqual(result.url, URL_A)
        self.assertEqual(result.cache_key, "id:1971033897")

    def test_different_release_covers_are_ambiguous(self):
        api = FakeApi(
            [
                song(1984997403, album="The Day My Father Died", url=URL_A),
                song(1971033897, album="Lost Myself", url=URL_B),
            ]
        )
        service = self.make_service(api)
        track = Track("Lost Myself", "SYML/Guy Garvey")
        with self.assertRaisesRegex(_AmbiguousCoverError, "多个同名同歌手"):
            service._resolve_cover(track)
        self.assertEqual(service.fetch(track), b"")
        with self.assertRaisesRegex(_AmbiguousCoverError, "多个同名同歌手"):
            service.fetch_original(track)

    def test_album_disambiguates_release(self):
        api = FakeApi(
            [
                song(1984997403, album="The Day My Father Died", url=URL_A),
                song(1971033897, album="Lost Myself", url=URL_B),
            ]
        )
        result = self.make_service(api)._resolve_cover(
            Track("Lost Myself", "SYML/Guy Garvey", album="Lost Myself")
        )
        self.assertEqual(result.url, URL_B)
        self.assertEqual(result.song_id, 1971033897)

    def test_duplicate_candidates_with_same_cover_are_accepted(self):
        api = FakeApi(
            [
                song(1, album="Edition A", url=URL_A),
                song(2, album="Edition B", url=URL_A),
            ]
        )
        result = self.make_service(api)._resolve_cover(
            Track("Lost Myself", "SYML/Guy Garvey")
        )
        self.assertEqual(result.url, URL_A)

    def test_cdn_aliases_with_same_image_path_are_accepted(self):
        api = FakeApi(
            [
                song(1, album="Edition A", url=URL_A),
                song(2, album="Edition B", url=URL_A_ALIAS),
            ]
        )
        result = self.make_service(api)._resolve_cover(
            Track("Lost Myself", "SYML/Guy Garvey")
        )
        self.assertEqual(CoverService._cover_identity(result.url), "/a/cover-a.jpg")

    def test_artist_feat_and_separator_variants_match_complete_combination(self):
        api = FakeApi([song(1, album="Edition A", url=URL_A)])
        result = self.make_service(api)._resolve_cover(
            Track("Lost Myself", "Guy Garvey feat. SYML")
        )
        self.assertEqual(result.song_id, 1)

    def test_same_text_with_different_ids_has_different_cache(self):
        api = FakeApi(detail_url=URL_A)
        service = self.make_service(api)
        first = service._resolve_cover(
            Track("Lost Myself", "SYML/Guy Garvey", netease_id=1)
        )
        second = service._resolve_cover(
            Track("Lost Myself", "SYML/Guy Garvey", netease_id=2)
        )
        self.assertNotEqual(first.cache_key, second.cache_key)
        self.assertNotEqual(service._cache_path(first), service._cache_path(second))

    def test_v5_text_cache_is_not_reused(self):
        api = FakeApi([song(1971033897, album="Lost Myself", url=URL_A)])
        service = self.make_service(api)
        session = FakeSession(VALID_IMAGE, URL_A)
        service.session.close()
        service.session = session

        track = Track("Lost Myself", "SYML/Guy Garvey")
        resolution = service._resolve_cover(track)
        self.assertTrue(str(service._cache_path(resolution)).endswith("_original_v6.img"))
        (service.cache_dir / "legacy_original_v5.img").write_bytes(image_bytes((1, 2, 3)))

        self.assertEqual(service.fetch(track), VALID_IMAGE)

        self.assertEqual(session.calls, 1)
        self.assertEqual(service._cache_path(resolution).read_bytes(), VALID_IMAGE)

    def test_exact_id_cache_is_used_before_song_detail(self):
        api = FakeApi(detail_error=RuntimeError("detail unavailable"))
        service = self.make_service(api)
        cache_path = service._cache_path_for_key("id:1971033897")
        cache_path.write_bytes(VALID_IMAGE)

        result = service.fetch_result(
            Track("Lost Myself", "SYML/Guy Garvey", netease_id=1971033897)
        )

        self.assertEqual(result["status"], "cache")
        self.assertEqual(result["data"], VALID_IMAGE)
        self.assertEqual(api.detail_calls, 0)
        self.assertEqual(api.search_calls, 0)

    def test_known_id_search_fallback_never_selects_another_release(self):
        api = FakeApi(
            [
                song(1, album="Wrong", url=URL_A),
                song(2, album="Exact", url=URL_B),
            ],
            detail_error=RuntimeError("detail unavailable"),
        )
        result = self.make_service(api)._resolve_cover(
            Track("Lost Myself", "SYML/Guy Garvey", netease_id=2)
        )
        self.assertEqual(result.song_id, 2)
        self.assertEqual(result.url, URL_B)

    def test_invalid_cached_bytes_are_replaced(self):
        api = FakeApi(detail_url=URL_A)
        service = self.make_service(api)
        path = service._cache_path_for_key("id:7")
        path.write_bytes(b"not-an-image")
        service.session.close()
        service.session = FakeSession(VALID_IMAGE, URL_A)

        result = service.fetch_result(
            Track("Lost Myself", "SYML/Guy Garvey", netease_id=7)
        )

        self.assertEqual(result["status"], "netease-song-detail")
        self.assertEqual(result["data"], VALID_IMAGE)
        self.assertEqual(path.read_bytes(), VALID_IMAGE)

    def test_fetch_result_reports_ambiguous_search_and_download_failures(self):
        ambiguous = self.make_service(
            FakeApi(
                [
                    song(1, album="Edition A", url=URL_A),
                    song(2, album="Edition B", url=URL_B),
                ]
            )
        ).fetch_result(Track("Lost Myself", "SYML/Guy Garvey"))
        self.assertEqual(ambiguous["status"], "ambiguous")

        search_error = self.make_service(
            FakeApi(search_error=RuntimeError("offline"))
        ).fetch_result(Track("Lost Myself", "SYML/Guy Garvey"))
        self.assertEqual(search_error["status"], "search-error")

        service = self.make_service(FakeApi(detail_url=URL_A))
        service.session.close()
        service.session = FakeSession(b"", URL_A, error=RuntimeError("timeout"))
        download_error = service.fetch_result(
            Track("Lost Myself", "SYML/Guy Garvey", netease_id=7)
        )
        self.assertEqual(download_error["status"], "download-error")

    def test_fetch_result_rejects_invalid_image_and_untrusted_redirect(self):
        service = self.make_service(FakeApi(detail_url=URL_A))
        service.session.close()
        service.session = FakeSession(b"not-an-image", URL_A)
        invalid = service.fetch_result(
            Track("Lost Myself", "SYML/Guy Garvey", netease_id=7)
        )
        self.assertEqual(invalid["status"], "invalid-image")

        service = self.make_service(FakeApi(detail_url=URL_A))
        service.session.close()
        service.session = FakeSession(VALID_IMAGE, "https://example.com/cover.jpg")
        redirected = service.fetch_result(
            Track("Lost Myself", "SYML/Guy Garvey", netease_id=7)
        )
        self.assertEqual(redirected["status"], "untrusted-redirect")

    def test_untrusted_client_url_is_not_used(self):
        api = FakeApi()
        service = self.make_service(api)
        result = service._resolve_cover(
            Track("Lost Myself", "SYML/Guy Garvey", cover_url="https://example.com/cover.jpg")
        )
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
