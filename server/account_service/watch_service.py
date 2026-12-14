"""本地服务的单实例代码监听器，仅管理自己启动的进程。"""

import argparse
import ctypes
import hashlib
import logging
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from ctypes import wintypes

if os.name == "nt":
    import msvcrt


POLL_SECONDS = 0.5
STABLE_SECONDS = 2.0
SERVICE_DIR = Path(__file__).resolve().parent
WATCH_DIRS = (SERVICE_DIR, SERVICE_DIR.parent / "news_service")


def source_snapshot():
    files = {}
    for directory in WATCH_DIRS:
        for path in directory.glob("*.py"):
            if path.name.startswith("test_") or path.name == Path(__file__).name:
                continue
            files[path] = path.read_bytes()
        if directory.name == "news_service":
            page = directory / "index.html"
            files[page] = page.read_bytes()
    if not files:
        raise RuntimeError("未找到服务代码")
    return files


def snapshot_digest(files):
    digest = hashlib.sha256()
    for path, content in sorted(files.items()):
        digest.update(os.fsencode(str(path)))
        digest.update(b"\0")
        digest.update(hashlib.sha256(content).digest())
    return digest.digest()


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
        [sys.executable, "-u", str(launcher)], cwd=SERVICE_DIR.parent.parent,
        stdin=subprocess.DEVNULL, stdout=log_stream, stderr=subprocess.STDOUT,
        close_fds=True, env={**os.environ, "PAZUANI_ISOLATED_PORT": str(port)},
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


def watch(launcher, port, stop_path, log_stream):
    files = source_snapshot()
    validate_sources(files)
    accepted = snapshot_digest(files)
    observed = accepted
    changed_at = time.monotonic()
    child = start_service(launcher, port, log_stream)
    try:
        while True:
            time.sleep(POLL_SECONDS)
            if stop_path.exists():
                stop_path.unlink()
                stop_service(child)
                child = None
                logging.info("自动监听：按请求停止")
                return
            if child.poll() is not None:
                raise RuntimeError(f"服务意外退出，退出码 {child.returncode}；不自动重试")
            files = source_snapshot()
            current = snapshot_digest(files)
            now = time.monotonic()
            if current != observed:
                observed = current
                changed_at = now
            if observed == accepted or now - changed_at < STABLE_SECONDS:
                continue
            try:
                validate_sources(files)
            except SyntaxError:
                logging.exception("自动监听：代码语法错误，保留现有服务，等待后续修改")
                accepted = observed
                continue
            logging.info("自动监听：代码已稳定，准备重载")
            stop_service(child)
            child = None
            child = start_service(launcher, port, log_stream)
            accepted = observed
    finally:
        if child is not None and child.poll() is None:
            stop_service(child)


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
