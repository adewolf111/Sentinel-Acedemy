@echo off
REM Drag-and-drop launcher for generate_voiceover.py's `generate` subcommand.
REM Usage: drag a chunked-script manifest .json file onto this .bat file (or
REM double-click it and type/paste the manifest path when prompted).
REM Requires: python installed and on PATH, and a .env file in this same folder
REM containing ELEVENLABS_API_KEY=... (see generate_voiceover.py's _load_dotenv
REM note). Uses Jacob's locked voice_id by default - see character-bible.md.

setlocal
set MANIFEST=%~1
if "%MANIFEST%"=="" (
    set /p MANIFEST=Path to chunked script manifest JSON file:
)
if "%MANIFEST%"=="" (
    echo No manifest given. Drag a chunks.json file onto this .bat file, or
    echo run it and type the path when prompted.
    pause
    exit /b 1
)

set OUTDIR=%~dp1voiceover
if "%OUTDIR%"=="voiceover" set OUTDIR=%~dp0voiceover

cd /d "%~dp0"

echo.
echo Estimating cost first...
python generate_voiceover.py generate "%MANIFEST%" --estimate-only
echo.
set /p CONFIRM=Proceed with real generation at the cost shown above? (y/n):
if /i not "%CONFIRM%"=="y" (
    echo Cancelled - nothing generated.
    pause
    exit /b 0
)

python generate_voiceover.py generate "%MANIFEST%" --out-dir "%OUTDIR%"

echo.
echo Done. Voiceover saved to: %OUTDIR%
pause
