@echo off
setlocal
title Audit Desk - Stopping...
cd /d "%~dp0"

echo Stopping Audit Desk containers (data is kept, nothing is deleted)...
echo.
docker compose stop
echo.
echo Stopped. Double-click start-audit-desk.bat any time to bring it back up.
echo.
pause
