@echo off
cd /d "%~dp0"
if not exist "%~dp0bin\taskbar_stats.exe" goto python
start "" "%~dp0bin\taskbar_stats.exe"
exit /b %errorlevel%
:python
call "%~dp0_python.cmd"
start "" "%PYW%" "%~dp0taskbar_stats.py"
