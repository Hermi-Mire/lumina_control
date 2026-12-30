# Build portable Windows distribution of Lumina Control using PyInstaller.
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$PyInstaller = Join-Path $RepoRoot ".venv\Scripts\pyinstaller.exe"

if (-not (Test-Path $PyInstaller)) {
    Write-Host "Installing PyInstaller via TUNA mirror..."
    & $VenvPy -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple pyinstaller
}

Write-Host "Generating Lumina Control multi-resolution Windows icon..."
$env:QT_QPA_PLATFORM = "offscreen"
& $VenvPy -c "import sys; from pathlib import Path; from PySide6.QtWidgets import QApplication; from lumina_control.ui.branding import export_windows_ico; app = QApplication(sys.argv); export_windows_ico(Path('packaging/lumina_control.ico'))"
Remove-Item Env:\QT_QPA_PLATFORM -ErrorAction SilentlyContinue

Write-Host "Building portable distribution..."
& $PyInstaller --noconfirm --clean (Join-Path $RepoRoot "packaging\lumina_control.spec")
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

$OutDir = Join-Path $RepoRoot "dist\LuminaControl"

# Helper batch file for one-click diagnostics on target machines (e.g. RX550 desktop).
# Write in pure ASCII + CRLF so cmd.exe works cleanly on every Windows locale/codepage.
$DiagBat = @(
    '@echo off',
    'chcp 65001 >nul',
    'cd /d "%~dp0"',
    'echo Running Lumina Control multi-GPU diagnostics...',
    'LuminaControl.exe --diagnose >nul 2>&1',
    'echo.',
    'if exist "logs\diagnose_latest.txt" (',
    '    echo ================= Diagnose Report =================',
    '    type "logs\diagnose_latest.txt"',
    '    echo ===================================================',
    '    echo Full debug log: %~dp0logs\lumina_control.log',
    ') else (',
    '    echo Diagnose report not found. Please check logs\lumina_control.log',
    ')',
    'echo.',
    'pause'
) -join "`r`n"
[System.IO.File]::WriteAllText((Join-Path $OutDir "运行诊断.bat"), $DiagBat, [System.Text.Encoding]::ASCII)

$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
# Short portable usage note
$ReadmeTxt = @(
    'Lumina Control 绿色免安装版',
    '===========================',
    '',
    '1. 双击 LuminaControl.exe 启动单面板多显卡亮度控制中心（右下角系统托盘也会出现太阳图标）。',
    '2. 如果需要排查显卡/显示器兼容性（例如 AMD RX550 + Intel 核显双屏）：',
    '   - 双击「运行诊断.bat」，或在控制台执行：LuminaControl.exe --diagnose',
    '   - 诊断报告保存在：logs\diagnose_latest.txt',
    '   - 详细调试与报错日志保存在：logs\lumina_control.log（可在界面「诊断」弹窗或托盘右键点击「打开日志目录」直接定位）',
    '3. 若某台显示器仅支持 Gamma 软调光，建议先将显示器实体按键亮度调至 100%（或日常最高需求亮度），之后全交由软件统一向下调节。',
    '4. 退出软件会自动恢复 Gamma / 遮罩软调光，不会残留暗屏。'
) -join "`r`n"
[System.IO.File]::WriteAllText((Join-Path $OutDir "使用说明.txt"), $ReadmeTxt, $Utf8NoBom)

# Create portable ZIP automatically
$ZipPath = Join-Path $RepoRoot "dist\LuminaControl-portable.zip"
Remove-Item -Recurse -Force (Join-Path $OutDir "logs") -ErrorAction SilentlyContinue
Remove-Item -Force $ZipPath -ErrorAction SilentlyContinue
Compress-Archive -Path $OutDir -DestinationPath $ZipPath -CompressionLevel Optimal

# Compute total size
$TotalBytes = (Get-ChildItem -Path $OutDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
$TotalMB = [math]::Round($TotalBytes / 1MB, 2)
$ZipMB = [math]::Round((Get-Item $ZipPath).Length / 1MB, 2)
Write-Host ""
Write-Host "Build succeeded!"
Write-Host "Output folder: $OutDir ($TotalMB MB)"
Write-Host "Portable ZIP:  $ZipPath ($ZipMB MB)"
