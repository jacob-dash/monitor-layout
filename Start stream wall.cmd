@echo off
cd /d "%~dp0"
call "%~dp0_python.cmd"
start "" "%PYW%" "%~dp0stream_wall.py"
timeout /t 2 /nobreak >nul
start "" http://localhost:8791/
