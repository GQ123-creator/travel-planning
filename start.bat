@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo  Intelligent Travel Planner - Starting
echo ============================================

echo [1/2] Starting backend at http://localhost:8000
start "travel-planner-backend" cmd /k "cd /d "%~dp0backend" && python -m app.main"

echo [2/2] Starting frontend at http://localhost:5173
start "travel-planner-frontend" cmd /k "cd /d "%~dp0frontend" && npm run dev"

echo.
echo Backend:  http://localhost:8000/docs
echo Frontend: http://localhost:5173
echo Close the two windows to stop the services.
pause
