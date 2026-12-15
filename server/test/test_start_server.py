import base64
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe"), "需要 Windows PowerShell")
class StartServerTests(unittest.TestCase):
    def run_launcher(self, existing, diagnostics=False, test_user=False,
                     follow=False, startup_timeout=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            server = root / "server"
            account = server / "account_service"
            news = server / "news"
            runtime = root / "runtime"
            private = runtime / "private"
            account.mkdir(parents=True)
            news.mkdir(parents=True)
            if diagnostics or test_user:
                private.mkdir(parents=True)
            for path in (server / "watchdog_runner.py", server / "main.py",
                         news / "__init__.py", news / "index.html",
                         root / "python.exe"):
                path.touch()
            if diagnostics:
                (private / "enable-diagnostics").touch()
                (private / "requests.jsonl").touch()
            if test_user:
                (private / "collection-test-user.txt").touch()
            launcher = server / "start_server.ps1"
            shutil.copyfile(Path(__file__).resolve().parents[1] / "start_server.ps1", launcher)
            escaped = str(root).replace("'", "''")
            script = f"""
$root = '{escaped}'
$global:fakeExisting = ${str(existing).lower()}
$global:fakeQueries = 0
$global:fakeStarts = 0
$global:fakeTimeout = ${str(startup_timeout).lower()}
$global:fakeFollow = $false
function Get-NetTCPConnection {{
    $global:fakeQueries++
    if ($global:fakeExisting -or (-not $global:fakeTimeout -and $global:fakeQueries -gt 1)) {{
        [pscustomobject]@{{LocalAddress='127.0.0.1'; OwningProcess=200}}
    }}
}}
function Get-CimInstance {{
    param($ClassName, $Filter)
    if ($Filter -eq 'ProcessId=200') {{
        [pscustomobject]@{{ParentProcessId=300; CommandLine="$root\\server\\main.py"}}
    }} else {{
        [pscustomobject]@{{CommandLine="$root\\server\\watchdog_runner.py"}}
    }}
}}
function Get-Command {{ [pscustomobject]@{{Source='{sys.executable.replace("'", "''")}'}} }}
function Start-Sleep {{}}
function Start-Process {{
    param($FilePath, $ArgumentList, $WorkingDirectory, $WindowStyle, [switch]$PassThru)
    if ($WindowStyle -ne 'Hidden') {{ throw '监听器窗口未隐藏' }}
    $global:fakeStarts++
    $process = [pscustomobject]@{{Id=300; HasExited=$false}}
    $process | Add-Member -MemberType ScriptMethod -Name Refresh -Value {{}}
    $global:fakeProcess = $process
    return $process
}}
function Stop-Process {{
    param($Id)
    Write-Output 'FAKE_STOP'
    $global:fakeProcess.HasExited = $true
}}
function Wait-Process {{ param($Id, $Timeout) }}
function Get-Content {{
    param($LiteralPath, $Tail, [switch]$Wait, $Encoding)
    if (-not $Wait -or $Encoding -ne 'UTF8') {{ throw '日志跟随配置错误' }}
    $global:fakeFollow = $true
}}
& '{str(launcher).replace("'", "''")}' {' ' if follow else '-NoFollow'}
if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) {{ throw '入口失败' }}
if ($global:fakeStarts -ne {0 if existing else 1}) {{ throw '启动次数错误' }}
if ($global:fakeFollow -ne ${str(follow).lower()}) {{ throw '日志跟随状态错误' }}
if (-not (Test-Path "$root\\runtime\\private")) {{ throw '运行目录未创建' }}
if (-not (Test-Path "$root\\runtime\\resource-candidate-53184.log")) {{ throw '日志文件未创建' }}
if (-not $global:fakeExisting) {{
    if ($env:PAZUANI_SERVER_RUNTIME -ne "$root\\runtime") {{ throw '运行目录配置错误' }}
    if ([bool]$env:PAZUANI_LOCAL_DIAGNOSTIC_LOG -ne ${str(diagnostics).lower()}) {{
        throw '诊断开关错误'
    }}
    if ([bool]$env:PAZUANI_COLLECTION_FULL_TEST_USER_FILE -ne ${str(test_user).lower()}) {{
        throw '测试账号配置错误'
    }}
}}
"""
            encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
            result = subprocess.run(
                ["powershell.exe", "-NoLogo", "-NoProfile", "-EncodedCommand", encoded],
                capture_output=True, timeout=30,
            )
            if startup_timeout:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"FAKE_STOP", result.stdout)
            else:
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_existing_server_is_not_started_again(self):
        self.run_launcher(existing=True)

    def test_new_server_receives_neutral_runtime_and_opt_in_diagnostics(self):
        self.run_launcher(existing=False)
        self.run_launcher(existing=False, diagnostics=True, test_user=True)

    def test_server_root_entry_and_log_follow(self):
        self.run_launcher(existing=False, follow=True)

    def test_startup_timeout_stops_only_launched_watcher(self):
        self.run_launcher(existing=False, startup_timeout=True)


if __name__ == "__main__":
    unittest.main()
