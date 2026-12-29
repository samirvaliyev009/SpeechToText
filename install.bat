@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Azerbaycan Speech-to-Text: install
set "PYTHONUTF8=1"
set "PY="

if exist "scripts\install.py" goto search
echo ZIP faylini evvelce tam cixarin, sonra install.bat faylini hemin qovluqdan ise salin.
goto failed

:search
call :find
if defined PY goto install

echo Python 3.12, 3.13 ve ya 3.14 (64-bit) tapilmadi.
where winget >nul 2>nul
if errorlevel 1 goto manual
set "ANSWER=B"
set /p "ANSWER=Python 3.13 indi qurasdirilsin? [B/x]: "
if /i "%ANSWER%"=="X" goto manual
winget install -e --id Python.Python.3.13 --scope user --accept-source-agreements --accept-package-agreements
call :find
if defined PY goto install

:manual
echo.
echo Python 3.13 (64-bit) proqramini bu sehifeden qurasdirin ve install.bat faylini yeniden ise salin:
echo   https://www.python.org/downloads/windows/
goto failed

:install
%PY% scripts\install.py %*
if errorlevel 1 goto failed
echo.
if not defined STT_NO_PAUSE pause
exit /b 0

:failed
echo.
if not defined STT_NO_PAUSE pause
exit /b 1

:find
for %%V in (3.13 3.12 3.14) do call :try py -%%V
call :try python
for %%D in (313 312 314) do call :try "%LocalAppData%\Programs\Python\Python%%D\python.exe"
for %%D in (313 312 314) do call :try "%ProgramFiles%\Python%%D\python.exe"
exit /b 0

:try
if defined PY exit /b 0
%* scripts\check_python.py >nul 2>nul
if not errorlevel 1 set PY=%*
exit /b 0
