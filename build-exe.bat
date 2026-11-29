@echo off
setlocal
cd /d "%~dp0"

echo [1/4] Embedding the Discord Application ID...
python tools\make_build_info.py
if errorlevel 1 echo       no Application ID embedded - set client_id in config.json instead

echo [2/4] Installing/updating PyInstaller...
python -m pip install --upgrade --quiet pyinstaller
if errorlevel 1 goto :error

echo [3/4] Building dist\gta6-rpc\gta6-rpc.exe...
python -m PyInstaller --noconfirm --clean --onedir --noconsole ^
  --name gta6-rpc ^
  --add-data "config.example.json;." ^
  --version-file version_info.txt ^
  gta6_rpc.py
if errorlevel 1 goto :error

echo [4/4] Building the native launcher wrapper...
set "CC=gcc"
where gcc >nul 2>&1
if errorlevel 1 (
  if exist "C:\msys64\ucrt64\bin\gcc.exe" (
    set "CC=C:\msys64\ucrt64\bin\gcc.exe"
    set "PATH=C:\msys64\ucrt64\bin;%PATH%"
  ) else (
    echo GCC not found. Install MSYS2 UCRT64 or add gcc to PATH.
    goto :error
  )
)
"%CC%" -municode -mwindows -O2 -s -static -o dist\launcher-wrapper.exe installer\launcher-wrapper.c
if errorlevel 1 goto :error

echo.
echo Done: %CD%\dist\gta6-rpc\gta6-rpc.exe
echo Done: %CD%\dist\launcher-wrapper.exe
goto :eof

:error
echo.
echo Build failed.
exit /b 1
