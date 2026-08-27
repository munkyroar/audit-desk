@echo off
setlocal
title Audit Desk - Starting...

rem Always run from the folder this file lives in, no matter where it's
rem double-clicked from.
cd /d "%~dp0"

echo ============================================
echo   Audit Desk - starting local stack
echo ============================================
echo.
echo Folder: %cd%
echo.

rem Quick check that Docker Desktop's engine is actually reachable before we
rem try anything else -- this is the #1 reason this script would otherwise
rem fail with a confusing error.
docker info >nul 2>&1
if errorlevel 1 (
    echo Docker Desktop doesn't seem to be running yet.
    echo.
    echo Please open Docker Desktop from the Start menu, wait until it says
    echo "Engine running" in the bottom left, then double-click this file again.
    echo.
    pause
    exit /b 1
)

echo Docker is up. Building/starting containers...
echo (first run after a code change can take a minute or two)
echo.
docker compose up -d --build
if errorlevel 1 (
    echo.
    echo Something went wrong bringing the containers up. Scroll up for the
    echo error, or run:  docker compose logs backend --tail 100
    echo.
    pause
    exit /b 1
)

echo.
echo Waiting a few seconds for the backend health check...
timeout /t 8 /nobreak >nul

echo.
docker compose ps
echo.

echo Opening the app in your browser...
start "" "http://admin.localhost:8080"
start "" "http://portal.localhost:8080"

echo.
echo ============================================
echo   Done. Login as: root / RootPass1!
echo.
echo   Leave Docker Desktop running in the background --
echo   you can close this window and even PowerShell,
echo   the app keeps running until you shut down Docker
echo   Desktop or restart your PC.
echo ============================================
echo.
pause
