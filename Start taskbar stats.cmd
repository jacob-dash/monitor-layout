@echo off
cd /d "%~dp0"
call "%~dp0_python.cmd"
start "" "%PYW%" "%~dp0taskbar_stats.py"
