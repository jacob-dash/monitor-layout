@echo off
cd /d "%~dp0"
if not exist "%~dp0bin\layout_lock.exe" goto python
start "" "%~dp0bin\layout_lock.exe" watch --interval 0.5
exit /b %errorlevel%
:python
call "%~dp0_python.cmd"
start "" "%PYW%" "%~dp0screen_layout.py" watch --interval 0.5
