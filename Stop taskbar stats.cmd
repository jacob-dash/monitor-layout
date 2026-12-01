@echo off
cd /d "%~dp0"
if not exist "%~dp0bin\taskbar_stats.exe" goto python
"%~dp0bin\taskbar_stats.exe" --stop
exit /b %errorlevel%
:python
call "%~dp0_python.cmd"
"%PY%" "%~dp0taskbar_stats.py" --stop
