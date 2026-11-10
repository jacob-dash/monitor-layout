@echo off
cd /d "%~dp0"
"%USERPROFILE%\Anaconda3\python.exe" "%~dp0screen_layout.py" capture
pause
