@echo off
setlocal EnableExtensions
cd /d "%~dp0.."

set "HAS_DATA="
if exist "data.db" set "HAS_DATA=1"
if exist "demo.db" set "HAS_DATA=1"
if not defined HAS_DATA (
  echo No data.db or demo.db found. Nothing to delete.
  exit /b 0
)

echo ClassMate - Delete all data
echo Target files:
if exist "data.db" echo   data.db
if exist "demo.db" echo   demo.db
echo A backup will be created in backups\ before deletion.
echo.

for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmmss"') do set "STAMP=%%I"
if not defined STAMP (
  echo Failed to create backup timestamp. Aborting.
  exit /b 1
)
if not exist "backups" mkdir "backups"
if errorlevel 1 (
  echo Failed to create backups directory. Aborting.
  exit /b 1
)
if exist "data.db" (
  copy /y "data.db" "backups\data-%STAMP%.db" >nul
  if errorlevel 1 (
    echo Failed to back up data.db. Aborting.
    exit /b 1
  )
)
if exist "demo.db" (
  copy /y "demo.db" "backups\demo-%STAMP%.db" >nul
  if errorlevel 1 (
    echo Failed to back up demo.db. Aborting.
    exit /b 1
  )
)
echo Backup saved to backups\ (timestamp %STAMP%).
echo.
set "CONFIRM="
set /p "CONFIRM=Type DELETE-ALL-DATA to permanently delete these files: "
if not "%CONFIRM%"=="DELETE-ALL-DATA" (
  echo Cancelled. No files were deleted. Backup retained in backups\.
  exit /b 1
)
if exist "data.db" (
  del /f /q "data.db"
  if errorlevel 1 (
    echo Failed to delete data.db. Backup retained in backups\.
    exit /b 1
  )
)
if exist "demo.db" (
  del /f /q "demo.db"
  if errorlevel 1 (
    echo Failed to delete demo.db. Backup retained in backups\.
    exit /b 1
  )
)
echo All data deleted. Backup retained in backups\.
exit /b 0
