"""统一服务看门狗；业务代码由 server/main.py 组合启动。"""

import argparse
import ctypes
import logging
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from ctypes import wintypes

from watchdog.observers import Observer
from watchdog.tricks import AutoRestartTrick

if os.name == "nt":
    import msvcrt


POLL_SECONDS = 0.5
STABLE_SECONDS = 2.0
SERVER_DIR = Path(__file__).resolve().parent
WATCH_DIRS = (SERVER_DIR / "account_service", SERVER_DIR / "news")
WATCH_FILES = (SERVER_DIR / "main.py",)


def source_snapshot():
    files = {}
    for path in WATCH_FILES:
        files[path] = path.read_bytes()
    for directory in WATCH_DIRS:
        for path in directory.rglob("*.py"):
            if path.name.startswith("test_") or path.name == Path(__file__).name:
                continue
            files[path] = path.read_bytes()
        if directory.name == "news":
            page = directory / "index.html"
            files[page] = page.read_bytes()
    if not files:
        raise RuntimeError("未找到服务代码")
    return files


def validate_sources(files):
    for path, content in files.items():
        if path.suffix == ".py":
            compile(content, str(path), "exec", dont_inherit=True)


def acquire_singleton():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    ctypes.set_last_error(0)
    mutex = kernel.CreateMutexW(None, False, r"Local\PazuaniServiceWatcher")
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle(mutex)
        raise RuntimeError("自动监听器已运行")
    return mutex


def keep_children_in_job():
    class BasicLimit(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class ExtendedLimit(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimit),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = ExtendedLimit()
    limits.BasicLimitInformation.LimitFlags = 0x2000
    if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    return job


def port_is_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        result = connection.connect_ex(("127.0.0.1", port))
        if result == 0:
            return False
        if result == 10061:
            return True
        raise OSError(result, "无法检查服务端口")


def start_service(launcher, port, log_stream):
    if not port_is_free(port):
        raise RuntimeError(f"端口 {port} 已被占用，未启动服务")
    process = subprocess.Popen(
        [sys.executable, "-u", str(launcher)], cwd=SERVER_DIR,
        stdin=subprocess.DEVNULL, stdout=log_stream, stderr=subprocess.STDOUT,
        close_fds=True, env={**os.environ, "PAZUANI_SERVER_PORT": str(port)},
    )
    time.sleep(1)
    if process.poll() is not None:
        raise RuntimeError(f"服务启动失败，退出码 {process.returncode}")
    logging.info("自动监听：服务已启动 pid=%d", process.pid)
    return process


def stop_service(process):
    if process.poll() is not None:
        raise RuntimeError(f"服务已意外退出，退出码 {process.returncode}")
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("服务未能停止，不启动新实例") from error
    logging.info("自动监听：服务已停止 pid=%d", process.pid)


class ServiceReloader:
    def __init__(self, launcher, port, log_stream):
        self.trick = AutoRestartTrick([], debounce_interval=STABLE_SECONDS, restart_on_command_exit=False)
        self.launcher = launcher
        self.port = port
        self.log_stream = log_stream
        self.failure = None
        self.failed = threading.Event()
        self._native_restart = self.trick._restart_process
        self._native_event = self.trick.on_any_event
        # 使用原生重载调度，替换停启钩子以确认旧进程退出。
        self.trick._start_process = self._start_process
        self.trick._stop_process = self._stop_process
        self.trick._restart_process = self._restart_process
        self.trick.on_any_event = self.on_any_event

    @property
    def process(self):
        return self.trick.process

    @process.setter
    def process(self, process):
        self.trick.process = process

    def _start_process(self):
        if not self.trick._is_trick_stopping:
            self.process = start_service(self.launcher, self.port, self.log_stream)

    def _stop_process(self):
        if self.process is not None:
            process = self.process
            self.process = None
            stop_service(process)

    def _restart_process(self):
        with self.trick._stopping_lock:
            if self.trick._is_trick_stopping:
                return
            try:
                if self.process is None or self.process.poll() is not None:
                    raise RuntimeError("服务意外退出；不自动重试")
                try:
                    validate_sources(source_snapshot())
                except SyntaxError:
                    logging.exception("自动监听：代码语法错误，保留现有服务，等待后续修改")
                    return
                logging.info("自动监听：代码已稳定，准备重载")
                self._native_restart()
            except Exception as error:
                self.failure = error
                self.failed.set()

    def on_any_event(self, event):
        if event.is_directory or event.event_type not in ("created", "modified", "deleted", "moved"):
            return
        for name in (event.src_path, getattr(event, "dest_path", "")):
            path = Path(name)
            if path in WATCH_FILES:
                self._native_event(event)
                return
            in_account_service = path.is_relative_to(WATCH_DIRS[0])
            in_news = path.is_relative_to(WATCH_DIRS[1])
            if ((in_account_service and path.suffix == ".py" and
                 not path.name.startswith("test_") and path.name != Path(__file__).name)
                    or (in_news and path == WATCH_DIRS[1] / "index.html")):
                self._native_event(event)
                return


def watch(launcher, port, stop_path, log_stream):
    validate_sources(source_snapshot())
    reloader = ServiceReloader(launcher, port, log_stream)
    observer = Observer()
    for directory in {path.parent for path in WATCH_FILES}:
        observer.schedule(reloader.trick, str(directory), recursive=False)
    for directory in WATCH_DIRS:
        observer.schedule(reloader.trick, str(directory), recursive=True)
    observer.start()
    started = True
    try:
        reloader.trick.start()
        while not reloader.failed.wait(POLL_SECONDS):
            with reloader.trick._stopping_lock:
                if reloader.process is not None and reloader.process.poll() is not None:
                    code = reloader.process.returncode
                    reloader.process = None
                    raise RuntimeError(f"服务意外退出，退出码 {code}；不自动重试")
            if stop_path.exists():
                started = False
                reloader.trick.stop()
                stop_path.unlink()
                logging.info("自动监听：按请求停止")
                return
        raise reloader.failure
    finally:
        observer.stop()
        observer.join()
        if started:
            reloader.trick.stop()


def main():
    if os.name != "nt":
        raise RuntimeError("自动监听器仅支持 Windows")
    parser = argparse.ArgumentParser()
    parser.add_argument("--launcher", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--control-dir", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    if not args.launcher.is_file() or not args.control_dir.is_dir() or not args.log.is_file():
        parser.error("启动器、控制目录和日志必须已经存在")
    if not 1 <= args.port <= 65535:
        parser.error("端口无效")
    lock_path = args.control_dir / "service-watcher.lock"
    stop_path = args.control_dir / "service-watcher.stop"
    with lock_path.open("a+b") as lock, args.log.open("a", encoding="utf-8", buffering=1) as log_stream:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise RuntimeError("自动监听器已运行或锁不可用") from error
        logging.basicConfig(stream=log_stream, level=logging.INFO,
                            format="%(asctime)s %(levelname)s: %(message)s")
        try:
            mutex = acquire_singleton()
            job = keep_children_in_job()
            if stop_path.exists():
                raise RuntimeError("停止标记仍存在，请核对后手动移除")
            logging.info("自动监听：已启动 pid=%d", os.getpid())
            watch(args.launcher.resolve(), args.port, stop_path, log_stream)
        except Exception:
            logging.exception("自动监听：停止，需人工检查后恢复")
            raise
        finally:
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


if __name__ == "__main__":
    main()
