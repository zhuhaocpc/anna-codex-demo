# ANNA Local Runner 安装脚本（Windows）
# 用法：在仓库 runner 目录下运行  powershell -ExecutionPolicy Bypass -File .\install.ps1
# 可选：-InstallTask 注册登录自启计划任务
param([switch]$InstallTask)

$ErrorActionPreference = "Stop"
$src = $PSScriptRoot
$dest = Join-Path $env:USERPROFILE "anna-runner"

Write-Host "== 检查依赖 =="
foreach ($tool in @("py.exe", "git", "gh", "codex")) {
    $found = Get-Command $tool -ErrorAction SilentlyContinue
    if (-not $found) { throw "缺少 $tool，请先安装并确保在 PATH 中" }
    Write-Host ("  {0}: {1}" -f $tool, $found.Source)
}
$py = (Get-Command py.exe -CommandType Application | Select-Object -First 1).Source
& $py --version
if ($LASTEXITCODE -ne 0) { throw "py 无法启动 Python，请检查安装" }
gh auth status
if ($LASTEXITCODE -ne 0) { throw "gh 未登录，请先运行 gh auth login" }

Write-Host "== 安装到 $dest =="
New-Item -ItemType Directory -Force -Path $dest | Out-Null
Copy-Item (Join-Path $src "runner.py") $dest -Force
Copy-Item (Join-Path $src "config.example.json") $dest -Force
if (-not (Test-Path (Join-Path $dest "config.json"))) {
    Copy-Item (Join-Path $src "config.example.json") (Join-Path $dest "config.json")
    Write-Host "  已生成 config.json（默认白名单 zhuhaocpc/anna-codex-demo）"
} else {
    Write-Host "  保留已有 config.json"
}
Remove-Item (Join-Path $dest "STOP") -ErrorAction SilentlyContinue

$bat = Join-Path $dest "start-runner.bat"
"@echo off`r`ncd /d `"%~dp0`"`r`npy -u runner.py`r`npause" |
    Set-Content -Path $bat -Encoding ASCII
Write-Host "  启动脚本: $bat"

if ($InstallTask) {
    $user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute $py `
        -Argument "-u runner.py" -WorkingDirectory $dest
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
        -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
    Register-ScheduledTask -TaskName "ANNA Local Runner" -Action $action `
        -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    Write-Host "  已注册登录自启计划任务: ANNA Local Runner"
}

Write-Host "== 自检（dry-run）=="
Push-Location $dest
try {
    & $py -u runner.py --dry-run
    if ($LASTEXITCODE -ne 0) { throw "Runner 自检失败" }
} finally {
    Pop-Location
}
Write-Host "安装完成。启动: 双击 $bat，或在 $dest 运行 py -u runner.py"
Write-Host "停机: 在 $dest 新建名为 STOP 的空文件，或直接关掉窗口"
