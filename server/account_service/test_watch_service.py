import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import watch_service


class WatchServiceTests(unittest.TestCase):
    def test_existing_named_mutex_rejects_second_watcher(self):
        kernel = mock.Mock()
        kernel.CreateMutexW.return_value = 123
        with (mock.patch.object(watch_service.ctypes, "WinDLL", return_value=kernel),
              mock.patch.object(watch_service.ctypes, "set_last_error"),
              mock.patch.object(watch_service.ctypes, "get_last_error", return_value=183)):
            with self.assertRaisesRegex(RuntimeError, "已运行"):
                watch_service.acquire_singleton()
        kernel.CloseHandle.assert_called_once_with(123)

    def test_snapshot_ignores_tests_and_detects_real_code_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "app.py"
            source.write_text("value = 1", encoding="utf-8")
            (root / "test_app.py").write_text("test", encoding="utf-8")
            with mock.patch.object(watch_service, "WATCH_DIRS", (root,)):
                original = watch_service.source_snapshot()
                (root / "test_app.py").write_text("changed", encoding="utf-8")
                self.assertEqual(watch_service.snapshot_digest(original),
                                 watch_service.snapshot_digest(watch_service.source_snapshot()))
                source.write_text("value = 2", encoding="utf-8")
                self.assertNotEqual(watch_service.snapshot_digest(original),
                                    watch_service.snapshot_digest(watch_service.source_snapshot()))

    def test_stable_valid_change_stops_old_before_starting_new(self):
        old, new = mock.Mock(pid=10), mock.Mock(pid=11)
        old.poll.return_value = None
        new.poll.return_value = None
        source = Path("app.py")
        initial = {source: b"value = 1"}
        changed = {source: b"value = 2"}
        stop = mock.Mock()
        stop.exists.side_effect = [False, False, False, True]
        events = []
        with (mock.patch.object(watch_service, "source_snapshot", side_effect=[initial, changed, changed, changed]),
              mock.patch.object(watch_service.time, "sleep"),
              mock.patch.object(watch_service.time, "monotonic", side_effect=[0, 1, 2, 4]),
              mock.patch.object(watch_service, "start_service",
                                side_effect=lambda *args: events.append("start") or (old if events.count("start") == 1 else new)),
              mock.patch.object(watch_service, "stop_service",
                                side_effect=lambda child: events.append(f"stop:{child.pid}"))):
            watch_service.watch(Path("launcher.py"), 53184, stop, io.StringIO())
        self.assertEqual(events, ["start", "stop:10", "start", "stop:11"])
        stop.unlink.assert_called_once()

    def test_invalid_change_keeps_old_service_until_fixed(self):
        old, new = mock.Mock(pid=10), mock.Mock(pid=11)
        old.poll.return_value = None
        new.poll.return_value = None
        source = Path("app.py")
        initial = {source: b"value = 1"}
        invalid = {source: b"value ="}
        fixed = {source: b"value = 2"}
        stop = mock.Mock()
        stop.exists.side_effect = [False, False, False, False, True]
        events = []
        with (mock.patch.object(watch_service, "source_snapshot", side_effect=[initial, invalid, invalid, fixed, fixed]),
              mock.patch.object(watch_service.time, "sleep"),
              mock.patch.object(watch_service.time, "monotonic", side_effect=[0, 1, 4, 5, 8]),
              mock.patch.object(watch_service, "start_service",
                                side_effect=lambda *args: events.append("start") or (old if events.count("start") == 1 else new)),
              mock.patch.object(watch_service, "stop_service",
                                side_effect=lambda child: events.append(f"stop:{child.pid}"))):
            with self.assertLogs(level="ERROR"):
                watch_service.watch(Path("launcher.py"), 53184, stop, io.StringIO())
        self.assertEqual(events, ["start", "stop:10", "start", "stop:11"])

    def test_unexpected_child_exit_does_not_restart(self):
        child = mock.Mock(pid=10, returncode=1)
        child.poll.return_value = 1
        stop = mock.Mock()
        stop.exists.return_value = False
        with (mock.patch.object(watch_service, "source_snapshot", return_value={Path("a.py"): b"x = 1"}),
              mock.patch.object(watch_service.time, "sleep"),
              mock.patch.object(watch_service, "start_service", return_value=child) as start):
            with self.assertRaisesRegex(RuntimeError, "不自动重试"):
                watch_service.watch(Path("launcher.py"), 53184, stop, io.StringIO())
        start.assert_called_once()

    def test_conflicting_port_never_starts_child(self):
        with (mock.patch.object(watch_service, "port_is_free", return_value=False),
              mock.patch.object(watch_service.subprocess, "Popen") as start):
            with self.assertRaisesRegex(RuntimeError, "已被占用"):
                watch_service.start_service(Path("launcher.py"), 53184, io.StringIO())
        start.assert_not_called()

    def test_server_receives_configured_port(self):
        child = mock.Mock(pid=10)
        child.poll.return_value = None
        with (mock.patch.dict(watch_service.os.environ, {}, clear=True),
              mock.patch.object(watch_service, "port_is_free", return_value=True),
              mock.patch.object(watch_service.time, "sleep"),
              mock.patch.object(watch_service.subprocess, "Popen", return_value=child) as start):
            watch_service.start_service(Path("server.py"), 53184, io.StringIO())
        self.assertEqual(start.call_args.kwargs["env"]["PAZUANI_SERVER_PORT"], "53184")


if __name__ == "__main__":
    unittest.main()
