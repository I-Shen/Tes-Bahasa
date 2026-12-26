@echo off
setlocal EnableDelayedExpansion
title Lexxora v3.0 — Offline Language Learning ^& Examination Platform
cd /d "%~dp0"

echo ========================================================================
echo   LEXXORA v3.0 — OFFLINE LANGUAGE LEARNING ^& EXAMINATION PLATFORM
echo   English (CEFR / TOEFL iBT 2026 / IELTS) ^& Mandarin (CLEC HSK 3.0)
echo ========================================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Virtual environment .venv belum ditemukan. Menjalankan setup_env.bat ...
    call setup_env.bat
    if errorlevel 1 exit /b 1
)

set "HF_HOME=%CD%\models\.hf_cache"
set "HUGGINGFACE_HUB_CACHE=%CD%\models\.hf_cache\hub"
set "HF_HUB_OFFLINE=1"
set "LEXXORA_HOST=127.0.0.1"
set "LEXXORA_PORT=8000"
set "LEXXORA_LLAMA_PORT=8081"
set "LEXXORA_AUTOSTART_LLAMA=1"

echo [1/2] Memeriksa runtime GPU llama-server ^& database SQLite lokal ...
echo       Database : %CD%\data\lexxora.db
echo       Portal   : http://127.0.0.1:8000
echo.
echo [2/2] Membuka browser secara otomatis dalam 2 detik ...
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8000"

".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
