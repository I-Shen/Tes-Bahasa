# PRD v3.0: Lexxora — Offline Language Learning & Examination Platform
**Nama Sistem:** `Lexxora`  
**Direktori Sistem & Database:** `D:\Antigravity Google AI\Project\Lexxora` (`data\lexxora.db`)  
**Cakupan Kurikulum:** English (`CEFR A1–C2`, `ETS TOEFL iBT 2026`, `IELTS Academic/General`) & Mandarin (`CLEC HSK 3.0 Level 1–9`)  
**Filosofi Produk & Desain:** Premium Editorial Design + Modern SaaS Dashboard + Minimalist Content-First EdTech

---

## 1. Filosofi Desain & Sistem Visual (Anti-AI-Slop Standard)
Lexxora dirancang sebagai produk EdTech komersial kelas produksi dengan fokus penuh pada keterbacaan materi, hierarki informasi yang jernih, dan interaksi fungsional tanpa dekorasi berlebihan.

### 1.1 Sistem Visual & Tipografi
- **Palet Warna Terkendali (Light Editorial Base):**
  - *Canvas:* `#F8F9FA` (Warm Paper Gray) | *Surface:* `#FFFFFF` (Pure White) | *Subtle Surface:* `#F3F4F6`
  - *Border:* `1px solid #E5E7EB` (mengutamakan garis batas tipis dibanding bayangan tebal)
  - *Typography Ink:* Primary `#111827`, Secondary `#4B5563`, Muted `#6B7280`
  - *Primary Accent:* `#1E3A5F` (Deep Editorial Navy) | *Hover:* `#162C49`
  - *Functional Status:* Mastery/Success `#15803D`, Review/Warning `#B45309`, Error `#B91C1C`
- **Tipografi Multi-Aksara:**
  - UI & English: `Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`
  - Reading Editorial & Passage: `Georgia, "Source Serif 4", serif` (opsional untuk teks bacaan panjang akademik)
  - Simplified Chinese (Hanzi): `"PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif` (ukuran Hanzi minimal `20px–32px` pada kartu belajar agar guratan terbaca tajam)
  - Angka Skor & Timer: `font-variant-numeric: tabular-nums`
- **Grid Spasi & Sudut:** Sistem spasi ketat kelipatan **8px** (`8, 16, 24, 32, 48px`) dan radius sudut konsisten **8px–12px** (`16px` maksimum pada dialog modal).
- **Aturan Ketat Anti-AI-Slop:** Dilarang menggunakan gradasi ungu/biru mencolok, *glassmorphism*, bola bercahaya (*floating blobs*), ilustrasi AI generik, animasi berlebihan, atau **emoji sebagai ikon UI** (wajib menggunakan sistem ikon SVG garis `1.5px` yang konsisten).

---

## 2. Arsitektur Komputasi Offline (GTX 1660 Ti 6 GB VRAM + 16 GB RAM)

| Komponen | Lokasi Eksekusi | Teknologi Portable di `D:\Antigravity Google AI\Project\Lexxora` | Alokasi Memori | Fungsi Utama |
| :--- | :--- | :--- | :--- | :--- |
| **LLM Engine** | **GPU VRAM (6 GB)** | Portable `llama-server.exe` (CUDA) + Hugging Face `Qwen2.5-7B-Instruct-Q4_K_M.gguf` (`ctx-size 4096`, JSON Schema) | **~5.4 GB VRAM** | Evaluasi rubrik esai/speaking, generator soal terkontrol silabus, penjelasan ramah pemula. |
| **Offline TTS** | **CPU + System RAM** | `Kokoro-82M` / `Piper TTS` (ONNX CPU — English & Mandarin) | **0 MB VRAM** (~250 MB RAM) | Pemutaran audio soal Listening & contoh pelafalan kata/kalimat. |
| **Offline STT** | **CPU + System RAM** | `faster-whisper` (`base` / `small` kuantisasi `int8` di CPU) | **0 MB VRAM** (~400 MB RAM) | Transkripsi latihan Speaking mikrofon + analisis tempo & jeda bicara. |
| **Core Platform** | **CPU + Disk Lokal** | Python **FastAPI** + **SQLite (`lexxora.db`)** + Zero-CDN Frontend | **0 MB VRAM** (~150 MB RAM) | Mesin adaptif Elo + Spaced Repetition (FSRS-lite), bank kurikulum resmi, analitik belajar. |

---

## 3. Arsitektur Fitur & Pengalaman Pengguna

### 3.1 Dashboard Utama (Action-Oriented SaaS Layout)
Menggunakan tata letak asimetris fungsional (bukan tumpukan grid kartu seragam):
1. **Personalized Welcome & Daily Bar:** Ringkasan target aktif (`TOEFL iBT Band 4.5 / ~86`, `IELTS 6.5`, atau `HSK 3.0 Level 3`), indikator **Study Streak** (7 hari terakhir), dan pencapaian **Daily Learning Goal** (menit & tugas).
2. **Continue Learning Module:** Panel fokus utama untuk melanjutkan unit kurikulum terakhir dalam satu klik.
3. **Recommended Exercises:** Daftar latihan terkurasi otomatis dari `error_tags` terlemah pengguna (format baris tabel/daftar editorial yang ringkas dengan estimasi durasi).
4. **Weekly Learning Analytics:** Grafik batang SVG fungsional yang menampilkan durasi belajar aktual dan tingkat akurasi harian Senin–Minggu.
5. **Skill Proficiency Breakdown:** Pemetaan kemahiran terukur per dimensi (`Reading`, `Listening`, `Writing`, `Speaking`, serta `Hanzi/Lexical Range`).
6. **Upcoming Mock Exams:** Jadwal simulasi ujian berwaktu dengan tombol mulai langsung ke ruang ujian bebas gangguan.

### 3.2 Learning Experience (7 Antarmuka Terdedikasi)
Mendukung perpindahan mulus antara **English** dan **Mandarin (Hanzi, Pinyin, pemutaran pelafalan, bedah radikal, dan terjemahan Bahasa Indonesia yang jernih bagi orang awam)**:
1. **Vocabulary Flashcards & Spaced Repetition (SRS):** Kartu bolak-balik dengan audio pelafalan, konteks kalimat ujian, dan 4 tombol interval retensi (`Again`, `Hard`, `Good`, `Easy`) + tampilan *Empty State* bersih saat antrean harian tuntas.
2. **Grammar Lessons:** Materi tata bahasa berformat editorial ringkas—menjelaskan konsep menggunakan logika sehari-hari yang mudah dipahami orang awam tanpa jargon rumit, disertai latihan pengecekan pemahaman langsung.
3. **Listening Exercises:** Pemutar audio khusus dengan kontrol kecepatan (`0.85x` / `1.0x`), indikator progres, soal pemahaman, dan transkrip dwibahasa yang terbuka setelah menjawab.
4. **Reading Comprehension:** Tata letak belah dua (*split-pane*)—teks akademik bernomor paragraf di kiri (dengan fitur klik kosakata/Pinyin) dan soal pemahaman resmi di kanan.
5. **Writing Practice:** Latihan menulis berbasis tugas resmi (`TOEFL Academic Discussion & Email`, `IELTS Task 1/2`, `HSK 3.0 Composition & Translation`) dengan penghitung kata/karakter langsung, status pemrosesan AI yang jelas, penilaian 4 kriteria rubrik resmi, dan perbandingan revisi kalimat.
6. **Speaking Practice & Pronunciation Playback:** Latihan berbicara dengan mikrofon lokal, pemutaran contoh pelafalan standar, transkripsi `faster-whisper`, serta evaluasi kelancaran dan struktur jawaban.

### 3.3 Examination Experience (Distraction-Free CBT Mode)
Ruang ujian terisolasi yang menyembunyikan navigasi utama selama ujian berlangsung untuk **TOEFL iBT (2026 Format)**, **IELTS Academic**, dan **CLEC HSK 3.0**:
- **Top Control Header:** Nama seksi ujian, indikator progres (`Question X of Y`), **Countdown Timer (`tabular-nums`)**, tombol **Answer Sheet**, dan tombol penyelesaian ujian.
- **Question Navigation & Bookmarking:** Palet nomor soal interaktif yang membedakan status *Current*, *Answered*, *Unanswered*, dan *Bookmarked (Flagged for Review)*.
- **Controlled Audio Player & Answer Workspace:** Pemutar audio ujian sekali putar untuk seksi Listening serta lembar kerja bebas bantuan AI.
- **Results & Performance Analysis:** Rapor skor pasca-ujian berisi skor seksi & konversi CEFR resmi, analisis waktu, tabel tinjauan jawaban benar/salah disertai penjelasan ramah awam, dan tautan langsung ke latihan perbaikan.

---

## 4. Desain Responsif (Desktop, Tablet, Mobile)
- **Desktop (`>= 1024px`):** Sidebar navigasi vertikal kiri (`224px`) + area kerja utama 12 kolom dengan panel belah dua pada modul Reading dan Exam.
- **Tablet (`768px – 1023px`):** Sidebar ringkas + tata letak 2 kolom adaptif.
- **Mobile (`< 768px`):** Hierarki khusus perangkat genggam—header atas ringkas, **Bottom Navigation Bar** tetap (`Dashboard`, `Learn`, `SRS`, `Exam`), penumpukan konten satu kolom berbasis prioritas, serta *Answer Sheet* berbentuk *modal drawer* (`<dialog closedby="any">`).

---

## 5. Struktur Direktori & Milestone Pembangunan (`D:\Antigravity Google AI\Project\Lexxora`)

```text
D:\Antigravity Google AI\Project\Lexxora\
├── app\                    # FastAPI Backend, Elo + FSRS Engine, Rubric Evaluator, CPU Audio API
├── bin\                    # Portable llama.cpp CUDA runtime (llama-server.exe)
├── models\                 # Hugging Face Qwen2.5-7B GGUF & CPU TTS/Whisper models
├── curriculum\             # Verified Syllabus JSON (CEFR, ETS TOEFL 2026, IELTS, CLEC HSK 3.0)
├── data\
│   └── lexxora.db          # SQLite Database (user_profile, skill_elo, srs_cards, exam_attempts)
├── static\                 # Zero-CDN Editorial Frontend (CSS, JS, SVG Icons, Local CJK/Latin Typography)
├── scripts\
│   └── setup_models.py     # Pengunduh otomatis model Hugging Face ke Lexxora\models
└── Mulai_Lexxora.bat       # Peluncur lokal 1-klik
```

1. **Milestone 1:** Fondasi backend FastAPI, database `lexxora.db` (Elo + SRS), bank kurikulum resmi Inggris & HSK 3.0, serta skrip runtime portable `llama.cpp` CUDA.
2. **Milestone 2:** Implementasi penuh Frontend Editorial SaaS (Dashboard + 6 antarmuka Learning Experience + SRS + pre-fetching soal).
3. **Milestone 3:** Integrasi Writing/Speaking Rubric Grader dengan Qwen 7B JSON Schema serta pipeline audio offline CPU (`Kokoro/Piper TTS` & `faster-whisper int8`).
4. **Milestone 4:** Implementasi penuh Distraction-Free CBT Exam Suite (TOEFL, IELTS, HSK 3.0), analisis rapor performa, dan peluncur `Mulai_Lexxora.bat`.
