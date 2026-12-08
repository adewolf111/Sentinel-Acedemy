@echo off
REM Drag-and-drop launcher for generate_talking_clips.py's `generate` subcommand.
REM Usage: drag a clips manifest .json file onto this .bat file (or double-click
REM it and type/paste the manifest path when prompted).
REM Requires: python installed and on PATH, a .env file in this same folder
REM containing HEYGEN_API_KEY=..., and a one-time setup-avatar run already done
REM (see generate_talking_clips.py's docstring - talking_avatar_lock.json must
REM exist in this folder before this launcher will work).

setlocal
set MANIFEST=%~1
if "%MANIFEST%"=="" (
    set /p MANIFEST=Path to talking-clips manifest JSON file:
)
if "%MANIFEST%"=="" (
    echo No manifest given. Drag a clips_manifest.json file onto this .bat file, or
    echo run it and type the path when prompted.
    pause
    exit /b 1
)

if not exist "%~dp0talking_avatar_lock.json" (
    echo No talking_avatar_lock.json found in this folder yet.
    echo Run the one-time setup first:
    echo   python generate_talking_clips.py setup-avatar --photo "path\to\front_portrait.jpg"
    pause
    exit /b 1
)

set OUTDIR=%~dp1talking_clips
if "%OUTDIR%"=="talking_clips" set OUTDIR=%~dp0talking_clips

cd /d "%~dp0"

echo.
echo Estimating cost first...
python generate_talking_clips.py generate "%MANIFEST%" --estimate-only
echo.
echo NOTE: HeyGen lip-sync runs roughly $2-4 per minute of output - meaningfully
echo pricier than the image/video/voice generation steps. Double-check the
echo estimate above before confirming.
echo.
set /p CONFIRM=Proceed with real generation at the cost shown above? (y/n):
if /i not "%CONFIRM%"=="y" (
    echo Cancelled - nothing generated.
    pause
    exit /b 0
)

python generate_talking_clips.py generate "%MANIFEST%" --out-dir "%OUTDIR%"

echo.
echo Done. Talking clips saved to: %OUTDIR%
echo Watch each one back before it goes near the edit.
pause
