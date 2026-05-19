@echo off
setlocal
echo ==========================================
echo   STOPPING TRAFFIC MONITORING SYSTEM
echo ==========================================
echo.

call :kill_port 8000 "Backend"

call :kill_port 3030 "Frontend"

echo.
echo ==========================================
echo   SYSTEM TERMINATED
echo ==========================================
goto :end

:kill_port
set "PORT=%~1"
set "LABEL=%~2"
set "FOUND=0"
echo [INFO] Stopping %LABEL% ^(Port %PORT%^)...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr /R /C:":%PORT% .*LISTENING"') do (
    set "FOUND=1"
    call :kill_pid %%a
)
if "%FOUND%"=="0" (
    echo [INFO] No LISTENING process found on port %PORT%.
)
exit /b

:kill_pid
set "PID=%~1"
taskkill /f /pid %PID% > nul 2>&1
if errorlevel 1 (
    echo [WARN] Could not stop PID %PID% ^(may already be closed^).
) else (
    echo [OK] Stopped PID %PID%.
)
exit /b

:end
pause
