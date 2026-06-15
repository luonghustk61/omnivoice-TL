@echo off
setlocal

cd /d "%~dp0"

if exist "%~dp0tools\ffmpeg\bin\ffmpeg.exe" (
  set "PATH=%~dp0tools\ffmpeg\bin;%PATH%"
)

for /d %%D in ("%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-*-full_build\bin") do (
  if exist "%%D\ffmpeg.exe" set "PATH=%%D;%PATH%"
)

echo Starting OmniVoice demo at http://127.0.0.1:8001
echo Press Ctrl+C in this window to stop it.
".venv\Scripts\omnivoice-demo.exe" --ip 127.0.0.1 --port 8001

endlocal
