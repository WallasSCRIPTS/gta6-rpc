@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
    start "" pythonw "gta6_rpc.py"
) else (
    python "gta6_rpc.py"
)
