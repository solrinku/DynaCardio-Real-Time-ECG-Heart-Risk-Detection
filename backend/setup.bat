@echo off
:: DynaCardio — First-time setup script for Windows
:: Run from the backend\ folder

echo ============================================
echo  DynaCardio — First-time setup
echo ============================================
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found.
    echo Download from https://www.python.org/downloads/
    echo Make sure to check "Add Python to PATH" during install.
    pause
    exit /b 1
)
echo [OK] Python found:
python --version

:: Create venv
echo.
echo Creating virtual environment...
python -m venv venv
if errorlevel 1 (
    echo ERROR: Failed to create virtual environment.
    pause
    exit /b 1
)
echo [OK] Virtual environment created.

:: Activate and install
echo.
echo Installing dependencies (this takes 2-3 minutes)...
call venv\Scripts\activate
pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: pip install failed.
    pause
    exit /b 1
)
echo [OK] Dependencies installed.

:: Copy .env
if not exist ".env" (
    copy .env.example .env
    echo [OK] .env file created from template.
) else (
    echo [OK] .env already exists, skipping.
)

:: Create output directories
if not exist "data\mitdb" mkdir data\mitdb
if not exist "models"     mkdir models
echo [OK] Directories created.

echo.
echo ============================================
echo  Setup complete! Next steps:
echo.
echo  1. Download MIT-BIH data (run once):
echo     venv\Scripts\activate
echo     python scripts\download_data.py
echo.
echo  2. Train the model (run once, after data):
echo     python scripts\train_model.py
echo.
echo  3. Start everything:
echo     Double-click start_all.bat
echo ============================================
echo.
pause
