@echo off
setlocal EnableDelayedExpansion
title Lexxora v3.0 — Environment & Offline Model Setup
cd /d "%~dp0"

echo ========================================================================
echo   LEXXORA v3.0 — OTOMASI SETUP LINGKUNGAN ^& MODEL OFFLINE
echo   Lokasi Proyek : %CD%
echo   Target GPU    : NVIDIA CUDA (GTX 1660 Ti 6 GB VRAM) + CPU Audio
echo ========================================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python tidak ditemukan di PATH Windows. Pastikan Python 3.11 terpasang.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Membuat Python Virtual Environment lokal (.venv) ...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Gagal membuat virtual environment .venv.
        pause
        exit /b 1
    )
) else (
    echo [1/3] Virtual environment .venv sudah tersedia.
)

echo.
echo [2/3] Menginstal paket Python produksi ke dalam .venv ...
set "PIP_CACHE_DIR=%CD%\models\.pip_cache"
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Gagal menginstal dependensi Python. Periksa koneksi internet Anda.
    pause
    exit /b 1
)

echo.
echo [3/3] Mengunduh binary llama.cpp CUDA ^& Model Hugging Face ke folder lokal ...
set "HF_HOME=%CD%\models\.hf_cache"
set "HUGGINGFACE_HUB_CACHE=%CD%\models\.hf_cache\hub"
".venv\Scripts\python.exe" scripts\setup_lexxora.py %*
if errorlevel 1 (
    echo.
    echo [PERINGATAN] Sebagian unduhan belum selesai. Anda dapat menjalankan ulang setup_env.bat kapan saja untuk melanjutkan (resume).
    pause
    exit /b 1
)

echo.
echo ========================================================================
echo   SETUP SELESAI! Jalankan Mulai_Lexxora.bat untuk membuka aplikasi.
echo ========================================================================
if "%1"=="" pause
exit /b 0
