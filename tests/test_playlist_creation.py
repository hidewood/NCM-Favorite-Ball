from __future__ import annotations

from io import BytesIO
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from app.models import Playlist
from app.netease_api import NeteaseApi, NeteaseApiError


class FakeConfig:
    api_base_url = "http://127.0.0.1:3000"

    def get_cookie(self) -> str:
        return "test-cookie"


class PlaylistCreationTests(unittest.TestCase):
    def make_api(self) -> NeteaseApi:
        api = NeteaseApi(FakeConfig())
        self.addCleanup(api.session.close)
        return api

    def test_create_without_image_preserves_netease_default_cover(self):
        api = self.make_api()
        api._request = mock.Mock(
            side_effect=[
                {
                    "code": 200,
                    "playlist": {
                        "id": 1234567890123,
                        "name": "Night Drive",
                        "trackCount": 0,
                    },
                },
                {"code": 200},
            ]
        )
        api._upload_request = mock.Mock()

        result = api.create_playlist(
            "Night Drive",
            "Late-night favorites",
            "",
        )

        self.assertEqual(
            result["playlist"],
            Playlist(1234567890123, "Night Drive", 0),
        )
        self.assertEqual(result["warnings"], [])
        self.assertEqual(api._request.call_count, 2)
        self.assertEqual(
            api._request.call_args_list[0].args[0],
            "/playlist/create",
        )
        self.assertEqual(
            api._request.call_args_list[1].args[0],
            "/playlist/desc/update",
        )
        api._upload_request.assert_not_called()

    def test_cover_upload_posts_multipart_to_local_service(self):
        api = self.make_api()
        response = mock.Mock()
        response.json.return_value = {"code": 200}
        api.session.post = mock.Mock(return_value=response)

        result = api._upload_request(
            "/playlist/cover/update",
            params={"id": 77, "imgSize": 640},
            files={
                "imgFile": (
                    "playlist-cover.jpg",
                    b"jpeg-data",
                    "image/jpeg",
                )
            },
        )

        self.assertEqual(result, {"code": 200})
        call = api.session.post.call_args
        self.assertEqual(
            call.args[0],
            "http://127.0.0.1:3000/playlist/cover/update",
        )
        self.assertEqual(call.kwargs["params"]["cookie"], "test-cookie")
        self.assertIn("imgFile", call.kwargs["files"])
        response.raise_for_status.assert_called_once_with()

    def test_custom_cover_is_uploaded_after_creation(self):
        api = self.make_api()
        api._request = mock.Mock(
            return_value={
                "code": 200,
                "playlist": {"id": 88, "name": "Cover Test"},
            }
        )
        api._upload_request = mock.Mock(return_value={"code": 200})

        with mock.patch.object(
            api,
            "_prepare_playlist_cover",
            return_value=(b"jpeg-data", 640),
        ):
            result = api.create_playlist(
                "Cover Test",
                "",
                "C:/images/cover.png",
            )

        self.assertEqual(result["warnings"], [])
        call = api._upload_request.call_args
        self.assertEqual(call.args[0], "/playlist/cover/update")
        self.assertEqual(call.kwargs["params"]["id"], 88)
        self.assertEqual(call.kwargs["params"]["imgSize"], 640)
        self.assertEqual(
            call.kwargs["files"]["imgFile"],
            ("playlist-cover.jpg", b"jpeg-data", "image/jpeg"),
        )

    def test_metadata_failure_preserves_created_playlist_and_warns(self):
        api = self.make_api()
        api._request = mock.Mock(
            side_effect=[
                {
                    "code": 200,
                    "playlist": {"id": 99, "name": "Partial"},
                },
                {"code": 500, "message": "description rejected"},
            ]
        )

        result = api.create_playlist("Partial", "description")

        self.assertEqual(result["playlist"].id, 99)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("description rejected", result["warnings"][0])

    def test_invalid_create_response_is_rejected(self):
        api = self.make_api()
        api._request = mock.Mock(return_value={"code": 200})

        with self.assertRaisesRegex(NeteaseApiError, "没有返回歌单 ID"):
            api.create_playlist("No ID")

    def test_cover_is_center_cropped_and_encoded_as_square_jpeg(self):
        source_image = Image.new(
            "RGBA",
            (160, 80),
            (20, 100, 180, 128),
        )
        fake_stat = mock.Mock(st_size=1024)
        with (
            mock.patch.object(Path, "is_file", return_value=True),
            mock.patch.object(Path, "stat", return_value=fake_stat),
            mock.patch("PIL.Image.open", return_value=source_image),
        ):
            data, size = NeteaseApi._prepare_playlist_cover("wide.png")

        self.assertEqual(size, 80)
        with Image.open(BytesIO(data)) as prepared:
            self.assertEqual(prepared.format, "JPEG")
            self.assertEqual(prepared.size, (80, 80))
            self.assertEqual(prepared.mode, "RGB")

    def test_name_and_description_limits_are_enforced(self):
        api = self.make_api()
        with self.assertRaisesRegex(NeteaseApiError, "请输入歌单名称"):
            api.create_playlist(" ")
        with self.assertRaisesRegex(NeteaseApiError, "40 个字符"):
            api.create_playlist("x" * 41)
        with self.assertRaisesRegex(NeteaseApiError, "1000 个字符"):
            api.create_playlist("valid", "x" * 1001)


if __name__ == "__main__":
    unittest.main()
