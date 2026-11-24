@echo off
cd /d "%~dp0"
call "%~dp0_python.cmd"
"%PY%" "%~dp0stream_wall.py" --stop
