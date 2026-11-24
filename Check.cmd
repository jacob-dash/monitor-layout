@echo off
cd /d "%~dp0"
call "%~dp0_python.cmd"
"%PY%" "%~dp0tools\check.py"
pause
