# Paket Eksekusi & Daftar Unduhan Lengkap: Lexxora (v3.0)

Dokumen ini berisi:
1. **Daftar Lengkap File & Model yang Perlu Di-download** (disesuaikan khusus untuk PC Windows + Python 3.11.9 + NVIDIA GTX 1660 Ti 6 GB VRAM + RAM 16 GB).
2. **1x Master Prompt Siap Copy-Paste** untuk diberikan ke Agent di Chat Baru agar langsung memahami seluruh arsitektur, PRD, standar desain UI, kurikulum resmi, dan tahapan pembangunan **Lexxora**.

---

## Bagian 1: Daftar Lengkap yang Perlu Di-download (100% Lokal di Folder Lexxora)

Seluruh file di bawah ini disimpan di dalam `D:\Antigravity Google AI\Project\Lexxora\` (Drive D masih tersedia >830 GB) sehingga tidak mengotori Drive C dan aplikasi dapat berjalan **100% offline**:

### 1. Runtime Portable LLM untuk GPU NVIDIA (`Lexxora\bin\`)
Unduh **2 file ZIP** dari rilis resmi GitHub `https://github.com/ggml-org/llama.cpp/releases` (pilih rilis terbaru arsitektur Windows x64 CUDA 12.4):
- **Engine Server:** `llama-<versi>-bin-win-cuda-12.4-x64.zip` (~120 MB) -> ekstrak ke `D:\Antigravity Google AI\Project\Lexxora\bin\` (berisi `llama-server.exe`).
- **CUDA Runtime DLL (Wajib agar jalan tanpa install CUDA Toolkit 3 GB):** `cudart-llama-bin-win-cuda-12.4-x64.zip` (~420 MB) -> ekstrak ke folder `bin\` yang sama (berisi `cudart64_12.dll`, `cublas64_12.dll`, `cublasLt64_12.dll`).

### 2. Model Otak AI dari Hugging Face (`Lexxora\models\llm\`)
Pilih **Model Utama** (dan opsional Model Cadangan Ringan):
- **Model Utama (Rekomendasi Terbaik untuk 6 GB VRAM):**
  - Repo Hugging Face: `Qwen/Qwen3-8B-GGUF` (atau `Qwen/Qwen2.5-7B-Instruct-GGUF`)
  - Nama File (Single File): `Qwen3-8B-Q4_K_M.gguf` (~5.03 GB)
  - Lokasi Simpan: `D:\Antigravity Google AI\Project\Lexxora\models\llm\Qwen3-8B-Q4_K_M.gguf`
  - Parameter Jalan Aman GTX 1660 Ti: `-c 4096 -ngl 99 --port 8081` (total VRAM ~5.4 GB dari 6.0 GB).
- **Opsional Cadangan Super Ringan (jika membuka banyak aplikasi berat bersamaan):**
  - Repo Hugging Face: `Qwen/Qwen3-4B-GGUF` -> File: `Qwen3-4B-Q4_K_M.gguf` (~2.50 GB).

### 3. Model Suara Offline Berbasis CPU — 0 MB Beban VRAM (`Lexxora\models\audio\`)
Dijalankan murni di CPU + RAM 16 GB agar tidak berebut VRAM 6 GB dengan LLM:
- **Offline Speech-to-Text (Speaking Microphone):**
  - Repo Hugging Face: `Systran/faster-whisper-base` (~145 MB, kuantisasi `int8` CPU, mendukung English & Mandarin cepat).
  - Lokasi Simpan: `D:\Antigravity Google AI\Project\Lexxora\models\audio\whisper-base\`
- **Offline Text-to-Speech (Listening & Pelafalan Kata/Nada):**
  - Repo Hugging Face: `rhasspy/piper-voices` (ONNX CPU via `piper-tts`)
  - Suara Bahasa Inggris: `en/en_US/lessac/medium/en_US-lessac-medium.onnx` + file `.onnx.json` (~63 MB)
  - Suara Bahasa Mandarin: `zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx` + file `.onnx.json` (~63 MB)
  - Lokasi Simpan: `D:\Antigravity Google AI\Project\Lexxora\models\audio\piper\`

### 4. Paket Python Virtual Environment (`Lexxora\.venv\`)
Diinstal satu kali saat masih online ke dalam `.venv` lokal proyek (Python 3.11.9 sudah terpasang di PC):
- `fastapi`, `uvicorn[standard]`, `httpx`, `pydantic`, `python-multipart`, `huggingface_hub`, `faster-whisper`, `piper-tts`, `onnxruntime`, `numpy`.

*(Catatan: Agent baru dapat diminta membuatkan skrip otomatis `scripts/download_all.py` untuk mengunduh seluruh model Hugging Face dan binary di atas secara otomatis ke folder yang tepat).*

---

## Bagian 2: 1x Master Prompt untuk Chat Baru (Copy & Paste Seluruh Blok di Bawah Ini)

```text
Saya ingin membangun aplikasi produksi bernama "Lexxora" di direktori kerja:
D:\Antigravity Google AI\Project\Lexxora

PENTING — BACA DOKUMEN REFERENSI UTAMA TERLEBIH DAHULU:
Sebelum menulis kode atau merancang ulang apa pun, WAJIB baca penuh 2 dokumen spesifikasi final yang sudah saya siapkan di dalam folder proyek:
1. PRD Final v3.0: D:\Antigravity Google AI\Project\Lexxora\docs\PRD_LEXXORA_v3.md
2. Referensi Desain & Komponen UI Produksi: D:\Antigravity Google AI\Project\Lexxora\docs\DESIGN_REFERENCE_UI.html

KONTEKS HARDWARE PC SAYA (SUDAH TERVERIFIKASI):
- OS: Windows (PowerShell 5.1), Python 3.11.9 sudah terpasang.
- GPU: NVIDIA GeForce GTX 1660 Ti (VRAM 6144 MiB / 6 GB, Driver 610.88), RAM Sistem 16 GB.
- Penyimpanan: Drive D memiliki sisa ruang >830 GB. Seluruh kode, virtual environment (.venv), database SQLite (data\lexxora.db), binary portable llama.cpp CUDA (bin\), dan seluruh file model Hugging Face (models\) WAJIB disimpan terpusat di dalam D:\Antigravity Google AI\Project\Lexxora agar tidak mengotori sistem Windows dan berjalan 100% offline.

LIMA TUJUAN INTI SISTEM LEXXORA:
1. Platform belajar Bahasa Inggris (CEFR A1–C2, ETS TOEFL iBT Format Resmi 2026 [Skor Ganda Band 1.0–6.0 + Konversi 0–120], dan IELTS Academic Band 0–9.0) serta Bahasa Mandarin (CLEC HSK 3.0 Resmi 3 Tahap / Level 1–9) yang otomatis meng-adjust tingkat kesulitan soal secara presisi (Elo Skill Rating + Micro-Units + Error Tagging + Spaced Repetition FSRS-lite di SQLite).
2. AI memahami profil kemampuan & titik lemah user, merekomendasikan latihan penambal kelemahan, dan WAJIB menjelaskan setiap koreksi/pembahasan menggunakan bahasa sehari-hari yang sangat mudah dimengerti orang awam (Zero-Jargon Pedagogy: tanpa istilah tata bahasa membingungkan, mengizinkan Code-Switching Rescue / ketik campur Bahasa Indonesia saat latihan awal, dilengkapi jembatan logika penutur Indonesia).
3. Kurikulum dikunci menggunakan database silabus & rubrik lokal terverifikasi internasional (curriculum\*.json) — mencakup CEFR Can-Do descriptors, Academic Word List (Coxhead), rubrik resmi ETS TOEFL iBT 2026 & 4 kriteria publik IELTS, serta kuota resmi kumulatif kosakata, pengenalan/penulisan Hanzi, dan poin grammar CLEC HSK 3.0 Level 1–9 — agar LLM 7B/8B tidak berhalusinasi di luar level user.
4. Berjalan 100% OFFLINE tanpa kebocoran CDN eksternal (Zero-CDN Policy untuk seluruh CSS, JS, SVG icons, dan font Latin/Simplified Chinese Hanzi). Beban hardware wajib dipisah ketat:
   - GPU VRAM (6 GB): Eksklusif untuk portable llama-server.exe (CUDA) menjalankan Qwen/Qwen3-8B-GGUF (Qwen3-8B-Q4_K_M.gguf, atau fallback Qwen3-4B-Q4_K_M.gguf / Qwen2.5-7B-Instruct Q4_K_M) dengan context window dibatasi 4096 (-c 4096) dan constrained JSON Schema output.
   - CPU + System RAM (16 GB): Eksklusif untuk pemrosesan suara offline (0 MB beban VRAM) menggunakan faster-whisper (Systran/faster-whisper-base int8 di CPU) untuk Speaking Microphone STT dan Piper TTS ONNX (rhasspy/piper-voices en_US & zh_CN di CPU) untuk Listening & pemutaran pelafalan.
5. Membentuk kesiapan penuh menghadapi ujian internasional nyata melalui ruang "Distraction-Free CBT Examination Mode" (TOEFL iBT, IELTS, HSK 3.0) lengkap dengan countdown timer, navigasi nomor soal, bookmark soal, answer sheet, pemutar audio ujian sekali putar, dan analisis rapor kesiapan ujian.

ATURAN KETAT DESAIN UI & FRONTEND (IKUTI DESIGN_REFERENCE_UI.html):
- Filosofi Desain: Kombinasi Premium Editorial Design + Modern SaaS Dashboard + Minimalist Content-First EdTech pada base latar terang/putih bersih (#F8F9FA canvas, #FFFFFF surface, border tipis 1px #E5E7EB, aksen utama Deep Editorial Navy #1E3A5F, sistem spasi 8px, border-radius konsisten 8px–12px / 16px modal).
- STRICT ANTI-AI-SLOP: DILARANG KERAS memakai gradasi ungu/biru, floating blobs/glowing orbs, glassmorphism, kartu membulat berlebihan, ilustrasi AI generik, animasi dekoratif berlebihan, grid kartu seragam berulang di tiap seksi, hero berukuran raksasa, atau EMOJI SEBAGAI IKON UI (wajib 100% ikon garis SVG 1.5px–1.75px yang konsisten).
- Responsif Penuh: Sidebar vertikal kiri pada Desktop dan hierarki khusus Mobile berupa top bar ringkas + fixed Bottom Navigation Bar (sembunyikan navigasi utama secara otomatis saat ujian aktif dimulai).
- Di aplikasi produksi, kompilasi/sediakan seluruh styling CSS secara lokal di folder static/css/ (TANPA script CDN eksternal apa pun agar tampilan utuh 100% saat Wi-Fi dimatikan).

TUGAS EKSEKUSI ANDA SEKARANG (MULAI SECARA BERTAHAP & TERUKUR):
1. Baca penuh docs\PRD_LEXXORA_v3.md dan docs\DESIGN_REFERENCE_UI.html.
2. Buat skrip otomasi setup & pengunduhan (`scripts\setup_lexxora.py` dan `setup_env.bat`) yang menyiapkan `.venv` lokal, mengunduh binary portable `llama.cpp` Windows CUDA (`llama-*-bin-win-cuda-*` + `cudart-llama-bin-win-*`) ke `bin\`, serta mengunduh model Hugging Face (`Qwen3-8B-Q4_K_M.gguf`, `Systran/faster-whisper-base`, dan `piper-voices` en_US + zh_CN) ke `models\` lengkap dengan indikator progres dan pengecekan integritas file.
3. Bangun langsung Milestone 1 & Milestone 2 secara utuh dan fungsional (bukan sekadar placeholder):
   - Backend Python FastAPI (`app\`), database SQLite `data\lexxora.db` (skema penuh profil, Elo rating, SRS FSRS-lite, error tags, log latihan & ujian), seed database kurikulum resmi Inggris & Mandarin HSK 3.0 (`curriculum\`), klien `llama-server` dengan JSON Schema & background question pre-fetching, serta wrapper CPU TTS/STT dengan graceful fallback saat model sedang diunduh.
   - Frontend Zero-CDN lengkap sesuai `DESIGN_REFERENCE_UI.html` (Dashboard 8 modul fungsional, Learning Studio 6 antarmuka: SRS Flashcards, Grammar Lesson ramah awam, Listening Player, Reading Split-Pane, Writing Rubric Grader, Speaking Coach, serta Distraction-Free CBT Mock Exam Suite untuk TOEFL iBT 2026, IELTS, dan HSK 3.0) + peluncur 1-klik `Mulai_Lexxora.bat`.
4. Verifikasi seluruh endpoint backend, koneksi database `lexxora.db`, dan uji jalankan server lokal hingga siap dipakai.
```
