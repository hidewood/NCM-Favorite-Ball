from __future__ import annotations

import unittest
from unittest import mock

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app.config import Config
from app.process_watcher import _is_match
from app import ui
from app.ui import AppController


class ProcessWatcherTests(unittest.TestCase):
    def test_only_main_netease_process_names_match(self):
        self.assertTrue(_is_match("CloudMusic.exe"))
        self.assertTrue(_is_match("NeteaseCloudMusic.exe"))
        self.assertFalse(_is_match("cloudmusic_reporter.exe"))
        self.assertFalse(_is_match("cloudmusic_helper.exe"))


class ConfigTests(unittest.TestCase):
    def test_auto_precise_recognition_defaults_to_enabled_and_persists(self):
        config = Config.__new__(Config)
        config.data = {}
        self.assertTrue(config.auto_precise_recognition)

        with mock.patch.object(config, "save") as save:
            config.set_auto_precise_recognition(False)

        self.assertFalse(config.auto_precise_recognition)
        save.assert_called_once_with()

    def test_theme_defaults_validates_and_persists(self):
        config = Config.__new__(Config)
        config.data = {}
        self.assertEqual(config.theme_mode, "light")

        with mock.patch.object(config, "save") as save:
            config.set_theme_mode("lake")

        self.assertEqual(config.theme_mode, "lake")
        save.assert_called_once_with()

        config.data["theme_mode"] = "unknown"
        self.assertEqual(config.theme_mode, "light")


class PopupWindowTests(unittest.TestCase):
    def test_popup_uses_opaque_inner_surface_on_transparent_window(self):
        app = QApplication.instance() or QApplication([])
        popup = ui.PlaylistPopup("light")
        self.assertTrue(popup.testAttribute(Qt.WA_TranslucentBackground))
        self.assertTrue(popup.mask().isEmpty())
        self.assertTrue(popup.windowFlags() & Qt.NoDropShadowWindowHint)
        self.assertEqual(popup.objectName(), "popupWindow")
        self.assertEqual(popup.surface.objectName(), "popup")
        self.assertIs(popup.surface.parentWidget(), popup)
        popup.close()
        self.assertIsNotNone(app)


class _FakeCover:
    def __init__(self) -> None:
        self.cleared = False
        self.tooltip = ""

    def clear_cover(self) -> None:
        self.cleared = True

    def set_unavailable(self, message: str, error: bool = False) -> None:
        self.cleared = True
        self.tooltip = message

    def setToolTip(self, text: str) -> None:
        self.tooltip = text


class _FakePopup:
    def __init__(self) -> None:
        self.cover = _FakeCover()
        self.cover_data = b"previous-cover"

    def set_cover_data(self, data: bytes) -> None:
        self.cover_data = data


class CoverUiStateTests(unittest.TestCase):
    def test_empty_new_cover_result_clears_previous_artwork(self):
        controller = AppController.__new__(AppController)
        controller._cover_request_key = "new-song"
        controller.popup = _FakePopup()

        AppController._on_cover(
            controller,
            "new-song",
            {"data": b"", "status": "ambiguous", "message": "封面存在歧义"},
        )

        self.assertTrue(controller.popup.cover.cleared)
        self.assertEqual(controller.popup.cover.tooltip, "封面存在歧义")

    def test_late_old_cover_result_is_ignored(self):
        controller = AppController.__new__(AppController)
        controller._cover_request_key = "new-song"
        controller.popup = _FakePopup()

        AppController._on_cover(
            controller,
            "old-song",
            {"data": b"old-cover", "status": "cache", "message": ""},
        )

        self.assertFalse(controller.popup.cover.cleared)
        self.assertEqual(controller.popup.cover_data, b"previous-cover")

    def test_late_old_track_result_is_ignored(self):
        controller = AppController.__new__(AppController)
        controller._track_request_serial = 2
        controller.track = mock.sentinel.current_track
        controller.popup = mock.Mock()
        controller._load_cover = mock.Mock()

        AppController._on_track(controller, 1, mock.sentinel.old_track)

        self.assertIs(controller.track, mock.sentinel.current_track)
        controller.popup.set_track.assert_not_called()
        controller._load_cover.assert_not_called()


class _FakeBall:
    def __init__(self) -> None:
        self.visible = True
        self.channel_ready = None

    def set_channel_ready(self, ready: bool) -> None:
        self.channel_ready = ready

    def isVisible(self) -> bool:
        return self.visible

    def show(self) -> None:
        self.visible = True

    def raise_(self) -> None:
        return None

    def hide(self) -> None:
        self.visible = False


class _FakeProcessPopup:
    def __init__(self) -> None:
        self.hidden = False

    def hide(self) -> None:
        self.hidden = True


class PrecisionRestartLifecycleTests(unittest.TestCase):
    @staticmethod
    def controller() -> AppController:
        controller = AppController.__new__(AppController)
        controller.config = mock.Mock(
            auto_precise_recognition=True,
            cdp_port=9223,
        )
        controller.ball = _FakeBall()
        controller.popup = _FakeProcessPopup()
        controller._precision_restart_attempted = False
        controller._precision_restart_worker = None
        controller._prefetch_track = None
        controller._prefetch_track_key = ""
        controller._prefetch_cover_data = b""
        controller._prefetch_now_playing = mock.Mock()
        return controller

    def test_missing_cdp_triggers_only_one_restart_per_process_lifetime(self):
        controller = self.controller()

        def mark_attempted() -> None:
            controller._precision_restart_attempted = True

        controller._start_precision_restart = mock.Mock(side_effect=mark_attempted)
        with (
            mock.patch.object(ui, "is_netease_running", return_value=True),
            mock.patch.object(ui, "running_executable", return_value=""),
            mock.patch.object(ui, "cdp_port_open", return_value=False),
        ):
            controller.refresh_process_state()
            controller.refresh_process_state()

        controller._start_precision_restart.assert_called_once_with()
        self.assertFalse(controller.ball.channel_ready)

    def test_restart_attempt_is_not_reset_while_restart_worker_stops_player(self):
        controller = self.controller()
        controller._precision_restart_attempted = True
        controller._precision_restart_worker = object()

        with mock.patch.object(ui, "is_netease_running", return_value=False):
            controller.refresh_process_state()

        self.assertTrue(controller._precision_restart_attempted)

        controller._precision_restart_worker = None
        with mock.patch.object(ui, "is_netease_running", return_value=False):
            controller.refresh_process_state()

        self.assertFalse(controller._precision_restart_attempted)


if __name__ == "__main__":
    unittest.main()
