@echo off
setlocal EnableExtensions
cd /d "%~dp0.."
call :run seed.py --demo --force
if errorlevel 1 exit /b 1
call :run app.py --database demo.db %*
exit /b %errorlevel%

:run
if exist ".venv\Scripts\python.exe" goto :run_venv
where py >nul 2>nul
if not errorlevel 1 goto :run_py
where python >nul 2>nul
if not errorlevel 1 goto :run_python
echo Python not found. Install Python 3.10+ or create .venv first.
exit /b 1

:run_venv
".venv\Scripts\python.exe" %*
exit /b %errorlevel%

:run_py
py -3 %*
exit /b %errorlevel%

:run_python
python %*
exit /b %errorlevel%
