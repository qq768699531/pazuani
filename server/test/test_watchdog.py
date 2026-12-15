import base64
import http.client
import io
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import watchdog_runner as watchdog_runner


class WatchServiceTests(unittest.TestCase):
    def test_existing_named_mutex_rejects_second_watcher(self):
        kernel = mock.Mock()
        kernel.CreateMutexW.return_value = 123
        with (mock.patch.object(watchdog_runner.ctypes, "WinDLL", return_value=kernel),
              mock.patch.object(watchdog_runner.ctypes, "set_last_error"),
              mock.patch.object(watchdog_runner.ctypes, "get_last_error", return_value=183)):
            with self.assertRaisesRegex(RuntimeError, "已运行"):
                watchdog_runner.acquire_singleton()
        kernel.CloseHandle.assert_called_once_with(123)

    def test_conflicting_port_never_starts_child(self):
        with (mock.patch.object(watchdog_runner, "port_is_free", return_value=False),
              mock.patch.object(watchdog_runner.subprocess, "Popen") as start):
            with self.assertRaisesRegex(RuntimeError, "已被占用"):
                watchdog_runner.start_service(Path("launcher.py"), 53184, io.StringIO())
        start.assert_not_called()

    def test_failed_stop_keeps_marker_and_does_not_retry(self):
        child = mock.Mock(pid=10)
        child.poll.return_value = None
        stop = mock.Mock()
        stop.exists.return_value = True
        observer = mock.Mock()
        with (mock.patch.object(watchdog_runner, "source_snapshot", return_value={Path("a.py"): b"x = 1"}),
              mock.patch.object(watchdog_runner, "Observer", return_value=observer),
              mock.patch.object(watchdog_runner, "start_service", return_value=child),
              mock.patch.object(watchdog_runner, "stop_service", side_effect=RuntimeError("停止失败")) as stopping,
              mock.patch.object(watchdog_runner, "POLL_SECONDS", 0.001)):
            with self.assertRaisesRegex(RuntimeError, "停止失败"):
                watchdog_runner.watch(Path("launcher.py"), 53184, stop, io.StringIO())
        stop.unlink.assert_not_called()
        stopping.assert_called_once_with(child)

    def test_invalid_reload_keeps_service_and_later_fix_restarts(self):
        child, replacement = mock.Mock(pid=10), mock.Mock(pid=11)
        child.poll.return_value = None
        reloader = watchdog_runner.ServiceReloader(Path("launcher.py"), 53184, io.StringIO())
        reloader.process = child
        source = Path("app.py")
        with (mock.patch.object(watchdog_runner, "source_snapshot",
                                side_effect=[{source: b"value ="}, {source: b"value = 1"}]),
              mock.patch.object(watchdog_runner, "stop_service") as stop,
              mock.patch.object(watchdog_runner, "start_service", return_value=replacement) as start):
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
        reloader = watchdog_runner.ServiceReloader(Path("launcher.py"), 53184, io.StringIO())
        reloader.process = child
        with (mock.patch.object(watchdog_runner, "source_snapshot", return_value={Path("a.py"): b"x = 1"}),
              mock.patch.object(watchdog_runner, "stop_service", side_effect=RuntimeError("停止失败")) as stop,
              mock.patch.object(watchdog_runner, "start_service") as start):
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
        with (mock.patch.object(watchdog_runner, "source_snapshot", return_value={Path("a.py"): b"x = 1"}),
              mock.patch.object(watchdog_runner, "Observer"),
              mock.patch.object(watchdog_runner, "start_service", return_value=child) as start,
              mock.patch.object(watchdog_runner, "POLL_SECONDS", 0.001)):
            with self.assertRaisesRegex(RuntimeError, "不自动重试"):
                watchdog_runner.watch(Path("launcher.py"), 53184, stop, io.StringIO())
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
import watchdog_runner as watcher
watcher.acquire_singleton = lambda: None
watcher.keep_children_in_job = lambda: None
def watch(launcher, port, stop, log):
    (stop.parent / 'ready').touch()
    while not stop.exists():
        time.sleep(0.05)
watcher.watch = watch
sys.argv = ['watchdog_runner', '--launcher', sys.argv[1], '--port', '53184',
            '--control-dir', sys.argv[2], '--log', sys.argv[3]]
watcher.main()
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
            launcher, page, main_file = source / "launcher.py", news / "index.html", root / "main.py"
            page.write_text("first", encoding="utf-8")
            main_file.write_text("print('main')\n", encoding="utf-8")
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
                    watchdog_runner.watch(launcher, 53184, stop, log)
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
                  mock.patch.object(watchdog_runner, "WATCH_DIRS", (source, news)),
                  mock.patch.object(watchdog_runner, "WATCH_FILES", (main_file,)),
                  mock.patch.object(watchdog_runner, "POLL_SECONDS", 0.05),
                  mock.patch.object(watchdog_runner, "STABLE_SECONDS", 0.2),
                  mock.patch.object(watchdog_runner, "port_is_free", return_value=True),
                  mock.patch.object(watchdog_runner.subprocess, "Popen", side_effect=start_child)):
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
                    main_file.write_text("print('updated main')\n", encoding="utf-8")
                    wait_for_count(4)
                    self.assertIsNotNone(children[2].poll())
                    self.assertIsNone(children[3].poll())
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

    @unittest.skipUnless(os.name == "nt", "真实部署看门狗只支持 Windows")
    def test_isolated_deployment_runs_one_server_reloads_and_stops(self):
        source_server = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server_dir = root / "server"
            shutil.copytree(
                source_server,
                server_dir,
                ignore=shutil.ignore_patterns("test_*.py", "__pycache__", ".gitignore", ".gdignore"),
            )
            runtime = root / "runtime"
            private = runtime / "private"
            assets = root / "assets"
            (private).mkdir(parents=True)
            (assets / "UI").mkdir(parents=True)
            (assets / "UI" / "sample.assetbundle").write_bytes(b"isolated test resource")
            (runtime / "resource-root.txt").write_text(str(assets), encoding="utf-8")
            for name in ("AssetList.txt", "AssetListTutorial.txt"):
                (runtime / name).write_text("0,UI/sample,1,\n", encoding="ascii")
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", 0))
                port = reservation.getsockname()[1]
            log = runtime / f"resource-candidate-{port}.log"
            log.touch()
            stop = private / "service-watcher.stop"
            control = private
            launcher = server_dir / "main.py"
            watcher = server_dir / "watchdog_runner.py"
            env = {key: value for key, value in os.environ.items()
                   if not key.startswith("PAZUANI_")}
            env.update(PAZUANI_SERVER_RUNTIME=str(runtime), PYTHONDONTWRITEBYTECODE="1",
                       PYTHONIOENCODING="utf-8")
            command = [
                sys.executable, "-B", str(watcher), "--launcher", str(launcher),
                "--port", str(port), "--control-dir", str(control), "--log", str(log),
            ]
            watcher_pid_file = root / "watcher.pid"
            entry_script = f"""
& '{str(server_dir / 'start_server.ps1').replace("'", "''")}' -NoFollow -Port {port}
if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) {{ exit $LASTEXITCODE }}
$listener = Get-NetTCPConnection -State Listen -LocalPort {port} -ErrorAction Stop
$service = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
$watcher = Get-CimInstance Win32_Process -Filter "ProcessId=$($service.ParentProcessId)"
Set-Content -LiteralPath '{str(watcher_pid_file).replace("'", "''")}' -NoNewline $watcher.ProcessId
Wait-Process -Id $watcher.ProcessId
"""
            encoded_entry = base64.b64encode(entry_script.encode("utf-16le")).decode("ascii")
            process = subprocess.Popen(
                ["powershell.exe", "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-EncodedCommand", encoded_entry],
                cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            watcher_pid = None

            def read_log():
                return log.read_text(encoding="utf-8", errors="replace")

            def request(path):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                try:
                    connection.request("GET", path)
                    response = connection.getresponse()
                    return response.status, response.read()
                finally:
                    connection.close()

            def wait_for_news(text, timeout=30):
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail(f"看门狗提前退出: {process.stdout.read()!r}; 日志：{read_log()}")
                    try:
                        status, body = request("/news")
                        if status == 200 and text.encode() in body:
                            return
                    except (ConnectionRefusedError, TimeoutError, OSError):
                        pass
                    time.sleep(0.1)
                self.fail(f"新闻路由未提供预期内容：{text}; 日志：{read_log()}")

            try:
                wait_for_news("ローカル実装")
                deadline = time.monotonic() + 10
                while not watcher_pid_file.is_file() and time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail(f"启动器提前退出: {process.stdout.read()!r}")
                    time.sleep(0.05)
                watcher_pid = int(watcher_pid_file.read_text(encoding="utf-8"))
                status, _ = request("/api/v1/session")
                self.assertEqual(status, 401)
                status, body = request("/~app03/AssetBundles/v63000/AssetList_android.txt")
                self.assertEqual(status, 200)
                self.assertIn(b"UI/sample", body)
                self.assertIn("Server listening", read_log())

                second = subprocess.run(command, cwd=server_dir, env=env, capture_output=True, timeout=10)
                self.assertNotEqual(second.returncode, 0)
                self.assertIn("锁不可用", second.stderr.decode("utf-8", errors="replace"))
                self.assertEqual(request("/api/v1/session")[0], 401)

                app_source = server_dir / "account_service" / "app.py"
                app_source.write_text(
                    app_source.read_text(encoding="utf-8") + "\n# isolated reload verification\n",
                    encoding="utf-8",
                )
                deadline = time.monotonic() + 30
                while read_log().count("Server listening") < 2 and time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail(f"服务代码重载时看门狗退出: {process.stdout.read()!r}")
                    time.sleep(0.1)
                self.assertGreaterEqual(read_log().count("Server listening"), 2)

                page = server_dir / "news" / "index.html"
                page.write_text(
                    page.read_text(encoding="utf-8").replace("ローカル実装", "隔离更新"),
                    encoding="utf-8",
                )
                wait_for_news("隔离更新")
                self.assertGreaterEqual(read_log().count("Server listening"), 3)
                self.assertEqual(request("/api/v1/session")[0], 401)

                main_source = server_dir / "main.py"
                main_source.write_text(
                    main_source.read_text(encoding="utf-8") + "\n# isolated entry reload verification\n",
                    encoding="utf-8",
                )
                deadline = time.monotonic() + 30
                while read_log().count("Server listening") < 4 and time.monotonic() < deadline:
                    if process.poll() is not None:
                        self.fail(f"统一入口重载时看门狗退出: {process.stdout.read()!r}")
                    time.sleep(0.1)
                self.assertGreaterEqual(read_log().count("Server listening"), 4)
                self.assertEqual(request("/api/v1/session")[0], 401)

                stop.touch()
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    check = subprocess.run(
                        ["powershell.exe", "-NoLogo", "-NoProfile", "-Command",
                         f"Get-Process -Id {watcher_pid} -ErrorAction SilentlyContinue | "
                         "Select-Object -ExpandProperty Id"],
                        capture_output=True, timeout=5,
                    )
                    if not check.stdout.strip():
                        break
                    time.sleep(0.2)
                self.assertFalse(check.stdout.strip(), f"监听器未退出：{read_log()}")
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=5)
                self.assertFalse(stop.exists())
                with socket.socket() as probe:
                    self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)
                self.assertIn("按请求停止", read_log())
            finally:
                if process.poll() is None:
                    stop.touch()
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        if watcher_pid is not None:
                            stop_watcher = subprocess.run(
                                ["powershell.exe", "-NoLogo", "-NoProfile", "-Command",
                                 f"Stop-Process -Id {watcher_pid} -Force -ErrorAction SilentlyContinue"],
                                capture_output=True, timeout=10,
                            )
                        process.kill()
                        process.wait(timeout=10)
                if process.stdout:
                    process.stdout.close()


if __name__ == "__main__":
    unittest.main()
