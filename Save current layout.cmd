@echo off
cd /d "%~dp0"
call "%~dp0_python.cmd"
"%PY%" "%~dp0screen_layout.py" capture
pause
