@echo off
rem Where Python is, for every shortcut in this folder. The shortcuts call this file and then use
rem "%PY%" (with a console) or "%PYW%" (without). To use another Python, set PEPSI_PYTHON to its
rem folder, or change the line below; nothing else names a path.
if defined PEPSI_PYTHON goto have
if exist "%USERPROFILE%\Anaconda3\python.exe" set "PEPSI_PYTHON=%USERPROFILE%\Anaconda3"
:have
if defined PEPSI_PYTHON (
  set "PY=%PEPSI_PYTHON%\python.exe"
  set "PYW=%PEPSI_PYTHON%\pythonw.exe"
) else (
  set "PY=python.exe"
  set "PYW=pythonw.exe"
)
