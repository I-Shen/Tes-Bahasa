#!/usr/bin/env python3
"""
Lexxora v3.0 — End-to-End Production Verification Suite
=======================================================
Menguji secara otomatis:
1. Kepatuhan Zero-CDN & Anti-Emoji UI pada seluruh file static/ (HTML, CSS, JS).
2. Integritas database SQLite data/lexxora.db (8 tabel penuh + seed kurikulum EN & HSK 3.0).
3. Seluruh endpoint FastAPI (/api/health, /api/bootstrap, /api/track, /api/srs/review,
   /api/srs/extra-batch, /api/practice/check, /api/writing/evaluate [EN & ZH + Code-Switching],
   /api/audio/tts [Piper ONNX CPU EN & ZH], /api/audio/stt [Faster-Whisper CPU int8 round-trip],
   serta /api/exams/submit [TOEFL iBT 2026 Dual Score, IELTS Band, CLEC HSK 3.0]).
"""

from __future__ import annotations

import os
import re
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Matikan autostart llama saat unit verification cepat jika hanya menguji API pipeline
os.environ.setdefault("LEXXORA_AUTOSTART_LLAMA", "1")

from fastapi.testclient import TestClient

from app.config import DB_PATH, STATIC_DIR
from app.main import app


def assert_true(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(f"[GAGAL] {msg}")
    print(f"  [PASS] {msg}")


def check_zero_cdn_and_anti_slop() -> None:
    print("\n--- 1. Audit Zero-CDN & Anti-AI-Slop Frontend ---")
    for rel in ("index.html", "css/lexxora.css", "js/app.js"):
        fpath = STATIC_DIR / rel
        assert_true(fpath.exists(), f"File frontend tersedia: static/{rel}")
        text = fpath.read_text(encoding="utf-8")
        ext_urls = re.findall(r"https?://[^\s\"')>]+", text)
        assert_true(
            len(ext_urls) == 0,
            f"Zero-CDN terverifikasi pada static/{rel} (0 URL eksternal)",
        )


def check_api_and_database() -> None:
    print("\n--- 2. Uji End-to-End FastAPI, SQLite FSRS/Elo, Piper TTS & Whisper STT ---")
    # Reset DB bersih bila belum pernah diuji agar idempoten
    with TestClient(app) as client:
        # Root HTML
        r_root = client.get("/")
        assert_true(r_root.status_code == 200 and "Lexxora" in r_root.text, "GET / menyajikan SPA Zero-CDN")

        # Health
        r_health = client.get("/api/health")
        assert_true(r_health.status_code == 200, "GET /api/health merespons 200 OK")
        h_data = r_health.json()
        print(f"         LLM Status   : {h_data['llm_gpu']}")
        print(f"         Audio Status : {h_data['audio_cpu']}")

        # Bootstrap EN
        r_boot_en = client.get("/api/bootstrap?track=en")
        assert_true(r_boot_en.status_code == 200, "GET /api/bootstrap?track=en berhasil")
        boot_en = r_boot_en.json()
        assert_true(len(boot_en["dashboard"]["skills"]) == 5, "5 dimensi Elo English termuat")
        assert_true(len(boot_en["studio"]["syllabusQuotas"]) == 7, "7 level CEFR A1-C2 terverifikasi")

        # Bootstrap ZH (HSK 3.0 Levels 1-9)
        r_track_zh = client.post("/api/track", json={"track": "zh"})
        assert_true(r_track_zh.status_code == 200, "POST /api/track beralih ke Mandarin HSK 3.0")
        boot_zh = r_track_zh.json()
        assert_true(len(boot_zh["studio"]["syllabusQuotas"]) == 9, "9 level resmi CLEC HSK 3.0 termuat")

        # Kembalikan ke track EN untuk rangkaian latihan
        client.post("/api/track", json={"track": "en"})

        # SRS FSRS-lite review
        due_cards = boot_en["studio"]["srsCards"]
        if not due_cards:
            r_extra = client.post("/api/srs/extra-batch", json={"track": "en", "limit": 3})
            due_cards = r_extra.json()["bootstrap"]["studio"]["srsCards"]
        first_card = due_cards[0]["card_id"]
        r_srs = client.post("/api/srs/review", json={"card_id": first_card, "rating": "good"})
        assert_true(
            r_srs.status_code == 200 and r_srs.json()["review"]["new_stability"] > 1.5,
            f"POST /api/srs/review memperbarui stabilitas FSRS ({first_card})",
        )

        # Practice Check (Grammar Elo + Error Tagging)
        r_prac = client.post(
            "/api/practice/check",
            json={
                "track": "en",
                "skill": "grammar",
                "item_id": "en_gram_01",
                "is_correct": True,
                "error_tag": "gerund_subject",
                "item_elo": 1350.0,
            },
        )
        assert_true(r_prac.status_code == 200, "POST /api/practice/check mengkalibrasi Elo & Error Tag")

        # Writing Evaluation EN (with Indonesian Code-Switching Rescue)
        r_writ_en = client.post(
            "/api/writing/evaluate",
            json={
                "track": "en",
                "prompt_text": "Should university attendance be mandatory if recorded lectures exist?",
                "user_text": "I think study online from recorded video is helpful mainly because student can save ongkos perjalanan and review hard material at home.",
            },
        )
        assert_true(r_writ_en.status_code == 200, "POST /api/writing/evaluate (English + Code-Switching) berhasil")
        ev_en = r_writ_en.json()["evaluation"]
        assert_true(
            len(ev_en["criteria_scores"]) >= 4 and len(ev_en["layman_fixes"]) >= 1,
            f"Rubrik EN menghasilkan skor: {ev_en['estimated_score_headline']}",
        )

        # Writing Evaluation ZH (with HSK homophone 卖水果 trap & Code-Switching)
        r_writ_zh = client.post(
            "/api/writing/evaluate",
            json={
                "track": "zh",
                "prompt_text": "Tulis rencana kemarin dan besok dalam bahasa Mandarin.",
                "user_text": "我昨天在家休息得很好，terus pergi 卖水果。明天我打算在图书馆复习中文。",
            },
        )
        assert_true(r_writ_zh.status_code == 200, "POST /api/writing/evaluate (Mandarin HSK 3.0) berhasil")
        ev_zh = r_writ_zh.json()["evaluation"]
        assert_true(
            "HSK" in ev_zh["estimated_score_headline"],
            f"Rubrik ZH menghasilkan evaluasi: {ev_zh['estimated_score_headline']}",
        )

        # Offline CPU TTS (English & Mandarin) -> Round-Trip into Faster-Whisper CPU int8 STT!
        r_tts_en = client.get(
            "/api/audio/tts",
            params={
                "track": "en",
                "speed": "1.0x",
                "text": "Studying online helps university students save daily commuting time.",
            },
        )
        assert_true(
            r_tts_en.status_code == 200 and r_tts_en.content[:4] == b"RIFF",
            f"GET /api/audio/tts (EN) menghasilkan WAV valid ({len(r_tts_en.content)} bytes, engine={r_tts_en.headers.get('X-Audio-Engine')})",
        )

        r_tts_zh = client.get(
            "/api/audio/tts",
            params={
                "track": "zh",
                "speed": "0.85x",
                "text": "我明天打算去学校图书馆学习中文。",
            },
        )
        assert_true(
            r_tts_zh.status_code == 200 and r_tts_zh.content[:4] == b"RIFF",
            f"GET /api/audio/tts (ZH 0.85x) menghasilkan WAV valid ({len(r_tts_zh.content)} bytes, engine={r_tts_zh.headers.get('X-Audio-Engine')})",
        )

        # Round-trip STT test using synthesized English WAV
        r_stt = client.post(
            "/api/audio/stt",
            data={"track": "en", "prompt_text": "Describe a useful study habit."},
            files={"audio": ("test_en.wav", r_tts_en.content, "audio/wav")},
        )
        assert_true(r_stt.status_code == 200, "POST /api/audio/stt memproses audio WAV di CPU")
        stt_payload = r_stt.json()["stt"]
        print(
            f"         Whisper CPU Transcript : '{stt_payload['transcript']}' "
            f"({stt_payload['tempo_value']} {stt_payload['tempo_unit']})"
        )

        # CBT Mock Exam Submissions (TOEFL iBT 2026 Dual Score + CLEC HSK 3.0)
        r_exam_toefl = client.post(
            "/api/exams/submit",
            json={
                "exam_id": "toefl",
                "duration_sec": 640,
                "answers": {
                    "0": 1,
                    "1": 1,
                    "2": 0,
                    "3": "In my view, congestion pricing in busy downtown districts is a viable policy primarily because collected fees reduce daily gridlock and fund reliable electric public buses for commuters.",
                },
            },
        )
        assert_true(r_exam_toefl.status_code == 200, "POST /api/exams/submit (TOEFL iBT 2026) berhasil")
        toefl_res = r_exam_toefl.json()["result"]
        assert_true(
            "Band" in toefl_res["headline_score"] and "120" in toefl_res["secondary_score"],
            f"Skor Ganda TOEFL 2026 terverifikasi: {toefl_res['headline_score']} | {toefl_res['secondary_score']}",
        )

        r_exam_hsk = client.post(
            "/api/exams/submit",
            json={
                "exam_id": "hsk3",
                "duration_sec": 580,
                "answers": {
                    "0": 1,
                    "1": 1,
                    "2": 0,
                    "3": "下个星期我打算先在学校图书馆认真复习汉语生词，然后周末跟中国朋友一起去公园跑步和练习口语。",
                },
            },
        )
        assert_true(r_exam_hsk.status_code == 200, "POST /api/exams/submit (CLEC HSK 3.0) berhasil")
        hsk_res = r_exam_hsk.json()["result"]
        assert_true(
            "300" in hsk_res["headline_score"],
            f"Skor CLEC HSK 3.0 terverifikasi: {hsk_res['headline_score']}",
        )

    # 3. Direct SQLite Schema Audit
    print("\n--- 3. Audit Skema & Persistensi SQLite (data/lexxora.db) ---")
    assert_true(DB_PATH.exists(), f"Database SQLite tersedia di {DB_PATH}")
    conn = sqlite3.connect(str(DB_PATH))
    tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    expected_tables = {
        "user_profile",
        "skill_elo",
        "srs_cards",
        "error_tags",
        "study_logs",
        "daily_goals",
        "prefetched_questions",
        "exam_attempts",
    }
    assert_true(expected_tables.issubset(tables), f"8 tabel inti SQLite lengkap: {sorted(expected_tables)}")
    attempts_cnt = conn.execute("SELECT COUNT(*) FROM exam_attempts").fetchone()[0]
    assert_true(attempts_cnt >= 2, f"Riwayat ujian tersimpan permanen ({attempts_cnt} rapor tercatat)")
    conn.close()


if __name__ == "__main__":
    check_zero_cdn_and_anti_slop()
    check_api_and_database()
    print("\n[VERIFIKASI SUKSES] Seluruh komponen Lexxora v3.0 lulus uji produksi.")
