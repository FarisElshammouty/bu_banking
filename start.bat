@echo off
setlocal EnableDelayedExpansion
title ChaseGuard - Starting Servers...

echo ============================================
echo   ChaseGuard - Intelligent Banking Demo
echo ============================================
echo.

set "PROJECT_DIR=%~dp0"
set "FRONTEND_DIR=%PROJECT_DIR%frontend"
set "TERMINAL_DIR=%PROJECT_DIR%..\bu_banking_terminal"

:: ─────────────────────────────────────────────────────────────────
:: 1. Prerequisite checks
:: ─────────────────────────────────────────────────────────────────
echo [1/6] Checking prerequisites...
where python >nul 2>nul
if errorlevel 1 (
  echo   ERROR: 'python' not found in PATH. Install Python 3.11+ first.
  pause
  exit /b 1
)
where npm >nul 2>nul
if errorlevel 1 (
  echo   ERROR: 'npm' not found in PATH. Install Node 18+ first.
  pause
  exit /b 1
)
echo   python + npm OK

:: ─────────────────────────────────────────────────────────────────
:: 2. Apply Django migrations (idempotent, safe to re-run)
:: ─────────────────────────────────────────────────────────────────
echo.
echo [2/6] Applying database migrations...
pushd "%PROJECT_DIR%"
python manage.py migrate --settings=extra_credit_union.settings_local --noinput >nul 2>&1
if errorlevel 1 (
  echo   WARNING: migrate failed. Run it manually to see the error:
  echo     python manage.py migrate --settings=extra_credit_union.settings_local
) else (
  echo   migrations OK
)

:: ─────────────────────────────────────────────────────────────────
:: 3. Seed demo data (idempotent — get_or_create everywhere)
:: ─────────────────────────────────────────────────────────────────
echo.
echo [3/6] Seeding demo data (Alice, Bob, staff users, etc.)...
python manage.py seed_data --settings=extra_credit_union.settings_local >nul 2>&1
if errorlevel 1 (
  echo   WARNING: seed_data failed. Demo accounts may be missing.
) else (
  echo   seed OK ^(skip if already seeded^)
)
popd

:: ─────────────────────────────────────────────────────────────────
:: 4. Ollama (local Llama 3.1 for the chatbot)
::    Without it the chatbot falls back to a built-in heuristic.
:: ─────────────────────────────────────────────────────────────────
echo.
echo [4/6] Checking Ollama (chatbot LLM)...
:: Probe port 11434 — Ollama's default. If something's listening, assume
:: it's the daemon and don't double-spawn.
netstat -an | findstr ":11434" | findstr "LISTENING" >nul
if errorlevel 1 (
  where ollama >nul 2>nul
  if errorlevel 1 (
    echo   ollama not installed — chatbot will use heuristic fallback.
    echo   Install from https://ollama.com/ to get the local LLM path.
  ) else (
    echo   Starting Ollama daemon...
    start "ChaseGuard Ollama" cmd /k "ollama serve"
    timeout /t 2 /nobreak >nul
  )
) else (
  echo   Ollama already running on :11434
)

:: ─────────────────────────────────────────────────────────────────
:: 5. Application services
:: ─────────────────────────────────────────────────────────────────
echo.
echo [5/6] Launching application services...

:: Django backend — port 8000.
:: Uses --noreload because the in-process ScheduledPaymentRunner thread
:: in banking/apps.py shouldn't be duplicated by the autoreloader.
echo   - Django backend on :8000
start "ChaseGuard Backend" cmd /k "cd /d "%PROJECT_DIR%" && python manage.py runserver --settings=extra_credit_union.settings_local --noreload 8000"

:: React frontend — port 3000.
echo   - React frontend on :3000
start "ChaseGuard Frontend" cmd /k "cd /d "%FRONTEND_DIR%" && npm start"

:: NFC payment-card terminal — sibling repo, optional.
:: Owns the USB NFC reader via PC/SC and exposes :47823. Without it,
:: NFC programming + tap-to-pay-from-the-app are disabled. Cross-team
:: payments + everything else still work.
if exist "%TERMINAL_DIR%\local-terminal.py" (
  echo   - NFC terminal on :47823 ^(reader required^)
  start "ChaseGuard NFC Terminal" cmd /k "cd /d "%TERMINAL_DIR%" && set ACQUIRER_API_KEY=MTH8Jm4DQ137S3A3A9z0j90bPIIIbIRd && python local-terminal.py"
) else (
  echo   - NFC terminal: not found at %TERMINAL_DIR% — skipping
)

:: ─────────────────────────────────────────────────────────────────
:: 6. Open browser
:: ─────────────────────────────────────────────────────────────────
echo.
echo [6/6] Waiting for frontend to compile...
timeout /t 10 /nobreak >nul

echo Opening Chrome at http://localhost:3000 ...
start "" "http://localhost:3000"

echo.
echo ============================================
echo   ChaseGuard is running
echo --------------------------------------------
echo   Frontend:    http://localhost:3000
echo   Backend:     http://localhost:8000
echo   Swagger:     http://localhost:8000/api/swagger/
echo   NFC term:    http://localhost:47823 ^(if reader plugged in^)
echo   Ollama:      http://localhost:11434  ^(if installed^)
echo --------------------------------------------
echo   Demo logins ^(see ChaseGuard_Credentials.xlsx for the full list^):
echo     Customer:    alice@example.com / Customer123!
echo     Teller:      teller@chaseguard.co.uk / Teller123!
echo     Compliance:  compliance@chaseguard.co.uk / Compliance123!
echo     Admin:       admin@chaseguard.co.uk / Admin123!
echo ============================================
echo.
echo Close the spawned terminal windows to stop the services.
pause
