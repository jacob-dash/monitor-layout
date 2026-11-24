@echo off
cd /d "%~dp0"
call "%~dp0_python.cmd"
"%PY%" screen_layout.py restore-borders
pause
