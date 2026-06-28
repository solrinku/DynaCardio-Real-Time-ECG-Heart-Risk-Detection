@echo off
echo ============================================
echo  DynaCardio - Starting all services
echo ============================================
echo.

if not exist "venv\Scripts\activate.bat" (
    echo ERROR: venv not found. Run setup.bat first.
    pause & exit /b 1
)

echo Starting Queue Server (replaces RabbitMQ)...
start "DynaCardio Queue Server" cmd /k "venv\Scripts\activate && python queue_server.py"
timeout /t 3 /nobreak > nul

echo Starting API Server...
start "DynaCardio API Server" cmd /k "venv\Scripts\activate && python -m api.server"
timeout /t 3 /nobreak > nul

echo Starting Preprocessing Service...
start "DynaCardio Preprocessing" cmd /k "venv\Scripts\activate && python -m preprocessing.preprocess_service"
timeout /t 2 /nobreak > nul

echo Starting Replay Service...
start "DynaCardio Replay" cmd /k "venv\Scripts\activate && python -m replay.replay_service --record 100 --speed 1.0"

echo.
echo All 4 services started!
echo.
echo Dashboard: open index.html in your browser
echo       OR: http://localhost:8000/app
echo.
echo Queue status: http://localhost:5672/status
echo API health:   http://localhost:8000/health
echo.
pause
