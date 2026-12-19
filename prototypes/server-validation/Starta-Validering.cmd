@echo off
cd /d "%~dp0"
python setup_lan.py
if errorlevel 1 echo Valideringstjansten stoppades eller kunde inte starta.
pause
