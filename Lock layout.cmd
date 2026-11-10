@echo off
cd /d "%~dp0"
start "" "%USERPROFILE%\Anaconda3\pythonw.exe" "%~dp0screen_layout.py" watch --interval 0.5
