@echo off
setlocal
set "ROOT=%~dp0"
if not defined TRAFFIC_DEMO_MODE set "TRAFFIC_DEMO_MODE=true"

echo ==========================================
echo   STARTING TRAFFIC MONITORING SYSTEM
echo ==========================================
echo.

call :is_port_busy 8000
if not errorlevel 1 (
    echo [INFO] Backend already appears to be running on port 8000.
) else (
    echo [INFO] Starting Backend ^(Port 8000^)...
    cd /d "%ROOT%backend"
    if not exist ".\venv\Scripts\python.exe" (
        echo [ERROR] Missing backend virtual environment python at .\venv\Scripts\python.exe
        goto :end
    )
    start "Traffic AI Backend" cmd /k "set YOLO_AUTOINSTALL=False && set TRAFFIC_DEMO_MODE=%TRAFFIC_DEMO_MODE% && set TRAFFIC_PROFILE=balanced && .\venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000"
)

timeout /t 3 /nobreak > nul

call :is_port_busy 3030
if not errorlevel 1 (
    echo [INFO] Frontend already appears to be running on port 3030.
) else (
    echo [INFO] Starting Frontend ^(Port 3030^)...
    cd /d "%ROOT%frontend"
    where npm > nul 2>&1
    if errorlevel 1 (
        echo [ERROR] npm is not available in PATH.
        goto :end
    )
    start "Traffic AI Frontend" cmd /k "npm run dev -- --port 3030 --host 0.0.0.0"
)

echo.
echo ==========================================
echo   SYSTEM INITIALIZED
echo   Dashboard: http://localhost:3030
echo   API: http://localhost:8000
echo   Demo mode: %TRAFFIC_DEMO_MODE%
echo ==========================================
goto :end

:is_port_busy
set "PORT=%~1"
netstat -aon | findstr /R /C:":%PORT% .*LISTENING" > nul
if errorlevel 1 (
    exit /b 1
)
exit /b 0

:end
echo.
pause
