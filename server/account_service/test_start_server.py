import base64
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe"), "需要 Windows PowerShell")
class StartServerTests(unittest.TestCase):
    def run_launcher(self, existing, diagnostics=False, test_user=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            account = root / "server" / "account_service"
            private = root / "runtime" / "private"
            account.mkdir(parents=True)
            private.mkdir(parents=True)
            for path in (account / "watch_service.py", account / "resource_server.py",
                         root / "runtime" / "resource-root.txt",
                         root / "runtime" / "resource-candidate-53184.log",
                         private / "requests.jsonl", root / "python.exe", root / "pythonw.exe"):
                path.touch()
            if diagnostics:
                (private / "enable-diagnostics").touch()
            if test_user:
                (private / "collection-test-user.txt").touch()
            launcher = root / "start_server.ps1"
            shutil.copyfile(Path(__file__).with_name("start_server.ps1"), launcher)
            escaped = str(root).replace("'", "''")
            script = f"""
$root = '{escaped}'
$global:fakeExisting = ${str(existing).lower()}
$global:fakeQueries = 0
$global:fakeStarts = 0
function Get-NetTCPConnection {{
    $global:fakeQueries++
    if ($global:fakeExisting -or $global:fakeQueries -gt 1) {{
        [pscustomobject]@{{LocalAddress='127.0.0.1'; OwningProcess=200}}
    }}
}}
function Get-CimInstance {{
    param($ClassName, $Filter)
    if ($Filter -eq 'ProcessId=200') {{
        [pscustomobject]@{{ParentProcessId=300; CommandLine="$root\\server\\account_service\\resource_server.py"}}
    }} else {{
        [pscustomobject]@{{CommandLine="$root\\server\\account_service\\watch_service.py"}}
    }}
}}
function Get-Command {{ [pscustomobject]@{{Source="$root\\python.exe"}} }}
function Start-Sleep {{}}
function Start-Process {{
    $global:fakeStarts++
    $process = [pscustomobject]@{{Id=300; HasExited=$false}}
    $process | Add-Member -MemberType ScriptMethod -Name Refresh -Value {{}}
    return $process
}}
& "$root\\start_server.ps1" -NoFollow
if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) {{ throw '入口失败' }}
if ($global:fakeStarts -ne {0 if existing else 1}) {{ throw '启动次数错误' }}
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
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_existing_server_is_not_started_again(self):
        self.run_launcher(existing=True)

    def test_new_server_receives_neutral_runtime_and_opt_in_diagnostics(self):
        self.run_launcher(existing=False)
        self.run_launcher(existing=False, diagnostics=True, test_user=True)


if __name__ == "__main__":
    unittest.main()
