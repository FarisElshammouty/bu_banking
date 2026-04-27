@echo off
title ChaseGuard - Starting Servers...

echo ========================================
echo   ChaseGuard - Intelligent Banking
echo ========================================
echo.

set "PROJECT_DIR=%~dp0"

:: Start Django backend
echo Starting Django backend on port 8000...
start "ChaseGuard Backend" cmd /k "cd /d "%PROJECT_DIR%" && python manage.py runserver --settings=extra_credit_union.settings_local 8000"

:: Start React frontend
echo Starting React frontend on port 3000...
start "ChaseGuard Frontend" cmd /k "cd /d "%PROJECT_DIR%frontend" && npm start"

:: Wait for frontend to compile then open browser
echo.
echo Waiting for servers to start...
timeout /t 8 /nobreak >nul

echo Opening Chrome...
start "" "http://localhost:3000"

echo.
echo ========================================
echo   Both servers are running!
echo   Frontend: http://localhost:3000
echo   Backend:  http://localhost:8000
echo ========================================
echo.
echo Close the two server windows to stop.
pause
