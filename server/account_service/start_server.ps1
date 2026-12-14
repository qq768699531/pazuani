param([switch]$NoFollow, [switch]$EnableDiagnostics)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (Test-Path -LiteralPath (Join-Path $root 'watch_service.py') -PathType Leaf) {
    $root = Split-Path (Split-Path $root -Parent) -Parent
}
$runtime = Join-Path $root 'runtime'
$log = Join-Path $runtime 'resource-candidate-53184.log'
$watcher = Join-Path $root 'server\account_service\watch_service.py'
$launcher = Join-Path $root 'server\account_service\resource_server.py'
$control = Join-Path $runtime 'private'
$startedWatcher = $null
$ready = $false

try {
    foreach ($path in @($watcher, $launcher, $log, $control,
            (Join-Path $runtime 'resource-root.txt'),
            (Join-Path $root 'server\news\__init__.py'),
            (Join-Path $root 'server\news\index.html'))) {
        if (-not (Test-Path -LiteralPath $path)) {
            throw '服务文件或本地配置缺失，请检查安装目录。'
        }
    }

    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort 53184 -ErrorAction SilentlyContinue)
    if ($listeners.Count -gt 1) {
        throw '端口存在多个监听，未启动服务。'
    }
    if ($listeners.Count -eq 1) {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($listeners[0].OwningProcess)"
        $parent = if ($process) { Get-CimInstance Win32_Process -Filter "ProcessId=$($process.ParentProcessId)" }
        if ($listeners[0].LocalAddress -ne '127.0.0.1' -or
                -not $process -or -not $parent -or
                -not $process.CommandLine.Contains($launcher) -or
                -not $parent.CommandLine.Contains($watcher)) {
            throw '服务端口已被其他进程占用，未启动服务。'
        }
        Write-Host '服务已运行，不重复启动。'
    } else {
        $python = (Get-Command python.exe -ErrorAction Stop).Source
        $pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
        if (-not (Test-Path -LiteralPath $pythonw)) {
            throw '未找到 Python 图形进程启动器。'
        }
        & $python -c "import sys, watchdog; from importlib.metadata import version; sys.exit(version('watchdog') != '7.1.0')" 2>$null
        if ($LASTEXITCODE -ne 0) {
            throw 'watchdog 监听依赖缺失或版本不符，请按启动说明安装。'
        }
        foreach ($variable in @(Get-ChildItem Env: | Where-Object Name -Like 'PAZUANI_*')) {
            Remove-Item -LiteralPath "Env:\$($variable.Name)"
        }
        Remove-Item -LiteralPath 'Env:\PYTHONPATH' -ErrorAction SilentlyContinue
        $env:PYTHONDONTWRITEBYTECODE = '1'
        $env:PAZUANI_SERVER_RUNTIME = $runtime
        $diagnosticMarker = Join-Path $control 'enable-diagnostics'
        if ($EnableDiagnostics -or (Test-Path -LiteralPath $diagnosticMarker -PathType Leaf)) {
            $diagnostic = Join-Path $control 'requests.jsonl'
            if (-not (Test-Path -LiteralPath $diagnostic -PathType Leaf)) {
                throw '诊断日志文件不存在，未启动服务。'
            }
            $env:PAZUANI_LOCAL_DIAGNOSTIC_LOG = $diagnostic
        }
        $fullUser = Join-Path $control 'collection-test-user.txt'
        if (Test-Path -LiteralPath $fullUser) {
            $env:PAZUANI_COLLECTION_FULL_TEST_USER_FILE = $fullUser
        }
        $args = @(
            '-u', "`"$watcher`"", '--launcher', "`"$launcher`"", '--port', '53184',
            '--control-dir', "`"$control`"", '--log', "`"$log`""
        )
        $process = Start-Process -FilePath $pythonw -ArgumentList $args -WorkingDirectory $root -PassThru
        $startedWatcher = $process
        for ($i = 0; $i -lt 20; $i++) {
            Start-Sleep -Seconds 1
            $process.Refresh()
            if ($process.HasExited) { break }
            $listeners = @(Get-NetTCPConnection -State Listen -LocalPort 53184 -ErrorAction SilentlyContinue)
            if ($listeners.Count -eq 1 -and $listeners[0].LocalAddress -eq '127.0.0.1') {
                $child = Get-CimInstance Win32_Process -Filter "ProcessId=$($listeners[0].OwningProcess)"
                if ($child -and $child.ParentProcessId -eq $process.Id -and
                        $child.CommandLine.Contains($launcher)) {
                    $ready = $true
                    break
                }
                throw '服务端口被其他进程占用，请检查日志。'
            }
        }
        if (-not $ready) {
            throw '服务未能启动，请检查日志；不会自动重试。'
        }
        Write-Host '服务已启动。'
    }
    Write-Host "日志：$log"
    Write-Host '关闭此窗口只关闭日志显示，不停止服务。'
    if ($NoFollow) { return }
    Get-Content -LiteralPath $log -Tail 20 -Wait -Encoding UTF8
} catch {
    $message = $_.Exception.Message
    if ($startedWatcher -and -not $ready) {
        try {
            $startedWatcher.Refresh()
            if (-not $startedWatcher.HasExited) {
                Stop-Process -Id $startedWatcher.Id -ErrorAction Stop
                Wait-Process -Id $startedWatcher.Id -Timeout 10 -ErrorAction Stop
            }
        } catch {
            $startedWatcher.Refresh()
            if (-not $startedWatcher.HasExited) {
                Write-Host "无法停止本次启动的监听器：$($_.Exception.Message)"
            }
        }
    }
    Write-Host $message
    Write-Host "日志：$log"
    exit 1
}
