# ANNA Local Runner 安装脚本（Windows）
# 用法：在仓库 runner 目录下运行  powershell -ExecutionPolicy Bypass -File .\install.ps1
# 可选：-InstallTask 注册开机自启计划任务
param([switch]$InstallTask)

$ErrorActionPreference = "Stop"
$src = $PSScriptRoot
$dest = Join-Path $env:USERPROFILE "anna-runner"

Write-Host "== 检查依赖 =="
foreach ($tool in @("python", "git", "gh", "codex")) {
    $found = Get-Command $tool -ErrorAction SilentlyContinue
    if (-not $found) { throw "缺少 $tool，请先安装并确保在 PATH 中" }
    Write-Host ("  {0}: {1}" -f $tool, $found.Source)
}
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
"@echo off`r`ncd /d %USERPROFILE%\anna-runner`r`npython runner.py`r`npause" |
    Set-Content -Path $bat -Encoding ASCII
Write-Host "  启动脚本: $bat"

if ($InstallTask) {
    $action = New-ScheduledTaskAction -Execute "python.exe" `
        -Argument "runner.py" -WorkingDirectory $dest
    $trigger = New-ScheduledTaskTrigger -AtLogOn
    Register-ScheduledTask -TaskName "ANNA Local Runner" -Action $action `
        -Trigger $trigger -Force | Out-Null
    Write-Host "  已注册开机自启计划任务: ANNA Local Runner"
}

Write-Host "== 自检（dry-run）=="
Push-Location $dest
python runner.py --dry-run
Pop-Location
Write-Host "安装完成。启动: 双击 $bat，或在 $dest 运行 python runner.py"
Write-Host "停机: 在 $dest 新建名为 STOP 的空文件，或直接关掉窗口"
