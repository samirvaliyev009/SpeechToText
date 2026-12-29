@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Azerbaycan Speech-to-Text
set "PYTHONUTF8=1"
if exist ".venv\Scripts\python.exe" goto run
echo Proqram hele qurasdirilmayib. Evvelce install.bat faylini ise salin.
goto failed

:run
".venv\Scripts\python.exe" scripts\launcher.py start %*
if errorlevel 1 goto failed
if not defined STT_NO_PAUSE timeout /t 4 >nul
exit /b 0

:failed
if not defined STT_NO_PAUSE pause
exit /b 1
