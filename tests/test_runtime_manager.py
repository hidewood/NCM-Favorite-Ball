from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from app import runtime_manager
from app.runtime_manager import ApiServerManager


TEST_TEMP_ROOT = Path(__file__).resolve().parent / ".tmp"
TEST_TEMP_ROOT.mkdir(exist_ok=True)


class ApiLogMaintenanceTests(unittest.TestCase):
    def test_logs_are_sanitized_and_rotated(self):
        temp_dir = TemporaryDirectory(dir=TEST_TEMP_ROOT)
        self.addCleanup(temp_dir.cleanup)
        log_path = Path(temp_dir.name) / "api.log"
        log_path.write_bytes(
            b"GET /x?cookie=MUSIC_U=secret; os=pc&timestamp=1\n"
            + b"x" * 120
        )

        with mock.patch.object(runtime_manager, "API_LOG_MAX_BYTES", 100):
            ApiServerManager._maintain_logs(log_path)

        rotated = log_path.with_name("api.log.1")
        self.assertFalse(log_path.exists())
        self.assertTrue(rotated.exists())
        content = rotated.read_bytes()
        self.assertIn(b"cookie=[REDACTED]&timestamp=1", content)
        self.assertNotIn(b"MUSIC_U", content)
        self.assertNotIn(b"secret", content)


class ApiProcessOwnershipTests(unittest.TestCase):
    @staticmethod
    def manager() -> ApiServerManager:
        manager = ApiServerManager.__new__(ApiServerManager)
        manager.config = mock.Mock(api_port=3000)
        manager.owned_pid = None
        manager._listener_pid = mock.Mock(return_value=77)
        manager._server_fingerprint = mock.Mock(return_value="current")
        manager.online = mock.Mock(return_value=True)
        manager._terminate_pid = mock.Mock()
        manager._remove_process_file = mock.Mock()
        return manager

    def test_current_owned_server_is_adopted(self):
        manager = self.manager()
        manager._process_matches_project = mock.Mock(return_value=True)
        manager._read_process_file = mock.Mock(
            return_value={"pid": 77, "fingerprint": "current"}
        )
        self.assertTrue(manager._prepare_existing_server())
        self.assertEqual(manager.owned_pid, 77)
        manager._terminate_pid.assert_not_called()

    def test_legacy_or_outdated_project_server_is_restarted(self):
        manager = self.manager()
        manager._process_matches_project = mock.Mock(return_value=True)
        manager._read_process_file = mock.Mock(return_value={})
        self.assertFalse(manager._prepare_existing_server())
        manager._terminate_pid.assert_called_once_with(77)

    def test_foreign_listener_is_not_reused_or_terminated(self):
        manager = self.manager()
        manager._process_matches_project = mock.Mock(return_value=False)
        with self.assertRaisesRegex(RuntimeError, "其他程序占用"):
            manager._prepare_existing_server()
        manager._terminate_pid.assert_not_called()

    def test_stale_owned_marker_without_listener_is_cleaned(self):
        manager = self.manager()
        manager._listener_pid = mock.Mock(return_value=None)
        manager._read_process_file = mock.Mock(return_value={"pid": 88})
        manager._process_matches_project = mock.Mock(return_value=True)

        self.assertFalse(manager._prepare_existing_server())
        manager._terminate_pid.assert_called_once_with(88)
        manager._remove_process_file.assert_called_once_with(88)


if __name__ == "__main__":
    unittest.main()
