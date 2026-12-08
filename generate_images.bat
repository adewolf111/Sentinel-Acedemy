@echo off
REM Drag-and-drop launcher for generate_assets.py.
REM Usage: drag a manifest .json file onto this .bat file (or double-click it
REM and type/paste the manifest path when prompted).
REM Requires: python installed and on PATH, and a .env file in this same folder
REM containing XAI_API_KEY=xai-... (see generate_assets.py's _load_dotenv note).

setlocal
set MANIFEST=%~1
if "%MANIFEST%"=="" (
    set /p MANIFEST=Path to manifest JSON file:
)
if "%MANIFEST%"=="" (
    echo No manifest given. Drag a manifest.json file onto this .bat file, or
    echo run it and type the path when prompted.
    pause
    exit /b 1
)

set OUTDIR=%~dp1generated_assets
if "%OUTDIR%"=="generated_assets" set OUTDIR=%~dp0generated_assets

cd /d "%~dp0"

echo.
echo Estimating cost first...
python generate_assets.py "%MANIFEST%" --estimate-only
echo.
set /p CONFIRM=Proceed with real generation at the cost shown above? (y/n):
if /i not "%CONFIRM%"=="y" (
    echo Cancelled - nothing generated.
    pause
    exit /b 0
)

python generate_assets.py "%MANIFEST%" --out-dir "%OUTDIR%"

echo.
echo Done. Assets saved to: %OUTDIR%
pause
