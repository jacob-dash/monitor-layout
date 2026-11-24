@echo off
cd /d "%~dp0"
call "%~dp0_python.cmd"
start "" "%PYW%" "%~dp0screen_layout.py" watch --interval 0.5
