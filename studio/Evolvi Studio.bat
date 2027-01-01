@echo off
rem Double-click on Windows.
cd /d "%~dp0"
set PYTHON=python
where py >nul 2>nul && set PYTHON=py -3
%PYTHON% start.py %*
if errorlevel 1 pause
