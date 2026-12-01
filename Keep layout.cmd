@echo off
cd /d "%~dp0"
if not exist "%~dp0bin\layout_lock.exe" goto python
"%~dp0bin\layout_lock.exe" watch
pause
exit /b %errorlevel%
:python
call "%~dp0_python.cmd"
"%PY%" "%~dp0screen_layout.py" watch
pause
