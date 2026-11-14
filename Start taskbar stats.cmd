@echo off
cd /d "%~dp0"
start "" "%USERPROFILE%\Anaconda3\pythonw.exe" "%~dp0taskbar_stats.py"
