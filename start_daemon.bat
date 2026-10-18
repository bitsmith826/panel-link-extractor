@echo off
title Autonomous Web Panel Hunter - 24/7 Daemon
color 0B

echo =====================================================================
echo           AUTONOMOUS WEB PANEL HUNTER - 24/7 DAEMON
echo =====================================================================
echo  Mode: Zero-Login Background Hunter (Public Web Previews)
echo  Auto-Discovery, Health Checker, & 3-Project Real-Time Sync
echo =====================================================================
echo.

cd /d "%~dp0"

:: 1. Verifikasi Virtual Environment
if not exist "venv\Scripts\python.exe" (
    color 0C
    echo [ERROR] Virtual environment tidak ditemukan di .\venv!
    echo Jalankan instalasi terlebih dahulu:
    echo   python -m venv venv
    echo   .\venv\Scripts\pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

:DAEMON_LOOP
echo [%date% %time%] Memulai Autonomous Web Hunter Daemon...
echo Log detil dapat dipantau di hunter.log dan hunter_status.json
echo Tekan Ctrl+C untuk menghentikan daemon.
echo ---------------------------------------------------------------------

:: Jalankan python auto_hunter.py
venv\Scripts\python.exe auto_hunter.py --interval 60 --fast-pages 2 --deep-pages 15 --deep-interval 360

set EXIT_CODE=%ERRORLEVEL%
echo.
echo ---------------------------------------------------------------------
echo [%date% %time%] Daemon berhenti dengan exit code: %EXIT_CODE%

:: Jika dihentikan normal dengan Ctrl+C, exit code biasanya 0 atau 3221225786 (SIGINT)
if "%EXIT_CODE%"=="0" (
    echo [INFO] Hunter dihentikan secara normal oleh pengguna.
    pause
    exit /b 0
)

echo [WARNING] Proses keluar tidak terduga.
echo Memulai ulang otomatis dalam 10 detik... (Tekan Ctrl+C untuk batal)
timeout /t 10 /nobreak >nul
echo.
goto DAEMON_LOOP
