@echo off
cd /d "%~dp0"
start "" "%USERPROFILE%\Anaconda3\pythonw.exe" "%~dp0stream_wall.py"
timeout /t 2 /nobreak >nul
start "" http://localhost:8791/
