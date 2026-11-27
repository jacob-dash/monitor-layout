@echo off
call "%~dp0_python.cmd"
start "" "%PYW%" "%~dp0screen_translate.py"
