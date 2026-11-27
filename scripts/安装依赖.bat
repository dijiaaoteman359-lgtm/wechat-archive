@echo off
chcp 65001 >nul
cd /d "%~dp0.."

echo === Checking Python ===
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found. Python 3.11.6 has been verified; lower versions are not fully tested.
    pause
    exit /b 1
)

echo === Checking pip ===
python -m pip --version >nul 2>&1
if errorlevel 1 (
    echo [ERROR] pip not found. Please install pip.
    pause
    exit /b 1
)

echo === Installing runtime dependencies ===
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Core dependency installation failed. Check network or Python environment.
    pause
    exit /b 1
)

echo === Installing GUI dependencies ===
python -m pip install -r requirements-gui.txt
if errorlevel 1 (
    echo [ERROR] GUI dependency installation failed. Check network or Python environment.
    pause
    exit /b 1
)

echo.
echo === Done. Dependencies installed. ===
pause
