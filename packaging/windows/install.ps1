param(
  [string]$InstallDir = "$env:LOCALAPPDATA\OmniVoiceLocal"
)

$ErrorActionPreference = "Stop"
$payloadRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$sourceApp = Join-Path $payloadRoot "app"

function Write-Step($message) {
  Write-Host ""
  Write-Host "==> $message" -ForegroundColor Cyan
}

if (-not (Test-Path $sourceApp)) {
  throw "Installer payload is missing app folder: $sourceApp"
}

Write-Step "Installing OmniVoice Local to $InstallDir"
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
robocopy $sourceApp $InstallDir /E /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -gt 7) {
  throw "Failed to copy application files. robocopy exit code: $LASTEXITCODE"
}
$global:LASTEXITCODE = 0

$uv = Join-Path $InstallDir "tools\uv\uv.exe"
if (-not (Test-Path $uv)) {
  $uv = (Get-Command uv.exe -ErrorAction SilentlyContinue).Source
}
if (-not $uv) {
  Write-Step "Installing uv"
  powershell -ExecutionPolicy Bypass -NoProfile -Command "irm https://astral.sh/uv/install.ps1 | iex"
  $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
}
if (-not (Test-Path $uv)) {
  throw "uv.exe was not found after installation."
}

Write-Step "Installing Python 3.12"
& $uv python install 3.12

Write-Step "Installing OmniVoice Python dependencies. This downloads PyTorch and may take a while."
Push-Location $InstallDir
try {
  & $uv sync --python 3.12 --link-mode=copy
}
finally {
  Pop-Location
}

if (-not (Get-Command ffmpeg.exe -ErrorAction SilentlyContinue)) {
  $winget = (Get-Command winget.exe -ErrorAction SilentlyContinue).Source
  if ($winget) {
    Write-Step "Installing FFmpeg with winget"
    & $winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
  } else {
    Write-Host "FFmpeg was not found and winget is unavailable. WAV output still works, but some audio formats may fail." -ForegroundColor Yellow
  }
}

Write-Step "Creating Desktop shortcut"
$launcher = Join-Path $InstallDir "OmniVoice-Local.exe"
$shortcutPath = Join-Path ([Environment]::GetFolderPath("Desktop")) "OmniVoice Local.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $launcher
$shortcut.WorkingDirectory = $InstallDir
$shortcut.IconLocation = $launcher
$shortcut.Save()

Write-Step "Install complete"
Write-Host "Open OmniVoice Local from the Desktop shortcut, or run:" -ForegroundColor Green
Write-Host $launcher -ForegroundColor Green
Write-Host "The first model download may take a while on a new machine." -ForegroundColor Yellow

Start-Process -FilePath $launcher -WorkingDirectory $InstallDir
