import io
import os
import subprocess
import sys
import tempfile
import threading
import time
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

    def test_conflicting_port_never_starts_child(self):
        with (mock.patch.object(watch_service, "port_is_free", return_value=False),
              mock.patch.object(watch_service.subprocess, "Popen") as start):
            with self.assertRaisesRegex(RuntimeError, "已被占用"):
                watch_service.start_service(Path("launcher.py"), 53184, io.StringIO())
        start.assert_not_called()

    def test_failed_stop_keeps_marker_and_does_not_retry(self):
        child = mock.Mock(pid=10)
        child.poll.return_value = None
        stop = mock.Mock()
        stop.exists.return_value = True
        observer = mock.Mock()
        with (mock.patch.object(watch_service, "source_snapshot", return_value={Path("a.py"): b"x = 1"}),
              mock.patch.object(watch_service, "Observer", return_value=observer),
              mock.patch.object(watch_service, "start_service", return_value=child),
              mock.patch.object(watch_service, "stop_service", side_effect=RuntimeError("停止失败")) as stopping,
              mock.patch.object(watch_service, "POLL_SECONDS", 0.001)):
            with self.assertRaisesRegex(RuntimeError, "停止失败"):
                watch_service.watch(Path("launcher.py"), 53184, stop, io.StringIO())
        stop.unlink.assert_not_called()
        stopping.assert_called_once_with(child)

    def test_invalid_reload_keeps_service_and_later_fix_restarts(self):
        child, replacement = mock.Mock(pid=10), mock.Mock(pid=11)
        child.poll.return_value = None
        reloader = watch_service.ServiceReloader(Path("launcher.py"), 53184, io.StringIO())
        reloader.process = child
        source = Path("app.py")
        with (mock.patch.object(watch_service, "source_snapshot",
                                side_effect=[{source: b"value ="}, {source: b"value = 1"}]),
              mock.patch.object(watch_service, "stop_service") as stop,
              mock.patch.object(watch_service, "start_service", return_value=replacement) as start):
            with self.assertLogs(level="ERROR"):
                reloader._restart_process()
            stop.assert_not_called()
            start.assert_not_called()
            reloader._restart_process()
        stop.assert_called_once_with(child)
        start.assert_called_once()
        self.assertIs(reloader.process, replacement)

    def test_failed_reload_stop_never_starts_another_process(self):
        child = mock.Mock(pid=10)
        child.poll.return_value = None
        reloader = watch_service.ServiceReloader(Path("launcher.py"), 53184, io.StringIO())
        reloader.process = child
        with (mock.patch.object(watch_service, "source_snapshot", return_value={Path("a.py"): b"x = 1"}),
              mock.patch.object(watch_service, "stop_service", side_effect=RuntimeError("停止失败")) as stop,
              mock.patch.object(watch_service, "start_service") as start):
            reloader._restart_process()
        stop.assert_called_once_with(child)
        start.assert_not_called()
        self.assertTrue(reloader.failed.is_set())
        self.assertIsNone(reloader.process)

    def test_child_crash_exits_without_restarting(self):
        child = mock.Mock(pid=10, returncode=3)
        child.poll.return_value = 3
        stop = mock.Mock()
        stop.exists.return_value = False
        with (mock.patch.object(watch_service, "source_snapshot", return_value={Path("a.py"): b"x = 1"}),
              mock.patch.object(watch_service, "Observer"),
              mock.patch.object(watch_service, "start_service", return_value=child) as start,
              mock.patch.object(watch_service, "POLL_SECONDS", 0.001)):
            with self.assertRaisesRegex(RuntimeError, "不自动重试"):
                watch_service.watch(Path("launcher.py"), 53184, stop, io.StringIO())
        start.assert_called_once()

    def test_isolated_watchers_contend_for_control_lock(self):
        if os.name != "nt":
            self.skipTest("需要 Windows 文件锁")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            launcher, log = root / "launcher.py", root / "watch.log"
            launcher.touch()
            log.touch()
            script = """
import sys, time
import watch_service
watch_service.acquire_singleton = lambda: None
watch_service.keep_children_in_job = lambda: None
def watch(launcher, port, stop, log):
    (stop.parent / 'ready').touch()
    while not stop.exists():
        time.sleep(0.05)
watch_service.watch = watch
sys.argv = ['watch_service', '--launcher', sys.argv[1], '--port', '53184',
            '--control-dir', sys.argv[2], '--log', sys.argv[3]]
watch_service.main()
"""
            command = [sys.executable, "-c", script, str(launcher), str(root), str(log)]
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            first = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
            try:
                deadline = time.monotonic() + 10
                while not (root / "ready").exists() and time.monotonic() < deadline:
                    if first.poll() is not None:
                        self.fail(f"监听器提前退出: {first.stderr.read()!r}")
                    time.sleep(0.05)
                self.assertTrue((root / "ready").exists())
                second = subprocess.run(command, capture_output=True, timeout=10, env=env)
                self.assertNotEqual(second.returncode, 0)
                self.assertIn("锁不可用", second.stderr.decode("utf-8"))
                self.assertIsNone(first.poll())
            finally:
                (root / "service-watcher.stop").touch()
                try:
                    first.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    first.kill()
                    first.communicate()
                    self.fail("隔离监听器未停止")
            self.assertEqual(first.returncode, 0)

    def test_real_events_reload_code_and_news_and_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, news = root / "service", root / "news"
            source.mkdir()
            news.mkdir()
            launcher, page = source / "launcher.py", news / "index.html"
            page.write_text("first", encoding="utf-8")
            launcher.write_text("import time\nprint('started', flush=True)\ntime.sleep(60)\n", encoding="utf-8")
            log_path, stop = root / "watch.log", root / "stop"
            children, errors = [], []
            real_popen = subprocess.Popen

            def start_child(*args, **kwargs):
                child = real_popen(*args, **kwargs)
                children.append(child)
                return child

            def run_watch(log):
                try:
                    watch_service.watch(launcher, 53184, stop, log)
                except Exception as error:
                    errors.append(error)

            def wait_for_count(count):
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if len(children) >= count and "started" in log_path.read_text(encoding="utf-8"):
                        return
                    if errors:
                        raise errors[0]
                    time.sleep(0.05)
                self.fail(f"未观察到第 {count} 个进程")

            with (log_path.open("a", encoding="utf-8", buffering=1) as log,
                  mock.patch.object(watch_service, "WATCH_DIRS", (source, news)),
                  mock.patch.object(watch_service, "POLL_SECONDS", 0.05),
                  mock.patch.object(watch_service, "STABLE_SECONDS", 0.2),
                  mock.patch.object(watch_service, "port_is_free", return_value=True),
                  mock.patch.object(watch_service.subprocess, "Popen", side_effect=start_child)):
                thread = threading.Thread(target=run_watch, args=(log,))
                thread.start()
                try:
                    wait_for_count(1)
                    page.write_text("second", encoding="utf-8")
                    wait_for_count(2)
                    self.assertIsNotNone(children[0].poll())
                    deadline = time.monotonic() + 10
                    while log_path.read_text(encoding="utf-8").count("started") < 2 and time.monotonic() < deadline:
                        time.sleep(0.05)
                    self.assertGreaterEqual(log_path.read_text(encoding="utf-8").count("started"), 2)
                    launcher.write_text("import time\nprint('updated', flush=True)\ntime.sleep(60)\n", encoding="utf-8")
                    wait_for_count(3)
                    self.assertIsNotNone(children[1].poll())
                    deadline = time.monotonic() + 10
                    while "updated" not in log_path.read_text(encoding="utf-8") and time.monotonic() < deadline:
                        time.sleep(0.05)
                    contents = log_path.read_text(encoding="utf-8")
                    self.assertGreaterEqual(contents.count("started"), 2)
                    self.assertIn("updated", contents)
                finally:
                    stop.touch()
                    thread.join(timeout=10)
                    for child in children:
                        if child.poll() is None:
                            child.kill()
                            child.wait(timeout=10)
                self.assertFalse(thread.is_alive())
                self.assertFalse(errors)
                self.assertFalse(stop.exists())


if __name__ == "__main__":
    unittest.main()
