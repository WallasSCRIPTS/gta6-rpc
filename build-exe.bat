@echo off
setlocal
cd /d "%~dp0"

echo [1/3] Embedding the Discord Application ID...
python tools\make_build_info.py
if errorlevel 1 echo       no Application ID embedded - set client_id in config.json instead

echo [2/3] Installing/updating PyInstaller...
python -m pip install --upgrade --quiet pyinstaller
if errorlevel 1 goto :error

echo [3/3] Building dist\gta6-rpc\gta6-rpc.exe...
python -m PyInstaller --noconfirm --clean --onedir --noconsole ^
  --name gta6-rpc ^
  --add-data "config.example.json;." ^
  --version-file version_info.txt ^
  gta6_rpc.py
if errorlevel 1 goto :error

if exist config.json copy /y config.json dist\gta6-rpc\config.json >nul

echo.
echo Done: %CD%\dist\gta6-rpc\gta6-rpc.exe
goto :eof

:error
echo.
echo Build failed.
exit /b 1
