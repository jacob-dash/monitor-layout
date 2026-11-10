@echo off
cd /d "%~dp0"
"C:\Users\root\Anaconda3\python.exe" "%~dp0screen_layout.py" restore
if errorlevel 1 pause
