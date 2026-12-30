@echo off
setlocal
cd /d "%~dp0"
set "DB_ENGINE=%~1"
if "%DB_ENGINE%"=="" set "DB_ENGINE=sqlite"

echo ===================================================
echo PeopleHub HR Management System - %DB_ENGINE% mode
echo ===================================================
if "%DB_ENGINE%"=="mysql" (
    if not exist ".env" (
        echo Before using MySQL, copy .env.example to .env and edit the database settings.
        echo Create hrms_db in MySQL Workbench and start the MySQL service.
        goto failed
    )
)

if not exist ".venv\Scripts\python.exe" (
    where py >nul 2>&1
    if errorlevel 1 (
        python -m venv .venv
    ) else (
        py -3.12 -m venv .venv
        if errorlevel 1 py -3 -m venv .venv
    )
    if not exist ".venv\Scripts\python.exe" goto failed
)

set "PY=.venv\Scripts\python.exe"
if "%DB_ENGINE%"=="mysql" (
    "%PY%" -m pip install -r requirements-mysql.txt
) else (
    "%PY%" -m pip install -r requirements.txt
)
if errorlevel 1 goto failed
"%PY%" manage.py migrate --noinput
if errorlevel 1 goto failed
"%PY%" setup_local.py
if errorlevel 1 goto failed
echo.
echo Open http://127.0.0.1:8000/ in your browser.
echo Keep this window open. Press Ctrl+C to stop the server.
"%PY%" manage.py runserver 127.0.0.1:8000
if errorlevel 1 goto failed
goto end

:failed
echo.
echo Setup could not finish. Read the error above and see README.md.
pause
:end
endlocal
