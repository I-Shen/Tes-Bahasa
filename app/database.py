"""
Database SQLite Lexxora (data/lexxora.db) & Curriculum Loader
=============================================================
Menyimpan profil belajar, Elo rating multi-dimensi, kartu SRS FSRS-lite,
error tags kelemahan pengguna, riwayat latihan harian, soal pre-fetch AI,
serta hasil simulasi ujian CBT resmi.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Generator, Optional

from app.config import CURRICULUM_DIR, DB_PATH, ensure_runtime_dirs

_CURRICULUM_CACHE: Dict[str, Dict[str, Any]] = {}


def load_curriculum(track: str) -> Dict[str, Any]:
    if track not in ("en", "zh"):
        raise ValueError(f"Track tidak dikenali: {track}")
    if track in _CURRICULUM_CACHE:
        return _CURRICULUM_CACHE[track]

    fname = (
        "english_cefr_awl_rubrics.json"
        if track == "en"
        else "mandarin_hsk30_official.json"
    )
    fpath = CURRICULUM_DIR / fname
    with open(fpath, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    _CURRICULUM_CACHE[track] = data
    return data


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def local_today_str() -> str:
    return date.today().isoformat()


@contextmanager
def get_db() -> Generator[sqlite3.Connection, None, None]:
    ensure_runtime_dirs()
    conn = sqlite3.connect(str(DB_PATH), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS user_profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    display_name TEXT NOT NULL DEFAULT 'Ihsan',
    active_track TEXT NOT NULL DEFAULT 'en',
    daily_goal_minutes INTEGER NOT NULL DEFAULT 30,
    streak_days INTEGER NOT NULL DEFAULT 12,
    last_study_date TEXT NOT NULL,
    target_en_label TEXT NOT NULL DEFAULT 'IELTS Academic Band 6.5 (setara TOEFL iBT 2026 Band 4.5 / ~86)',
    target_zh_label TEXT NOT NULL DEFAULT 'CLEC HSK 3.0 Level 3 (2.245 kosakata kumulatif, 900 pengenalan Hanzi, + Speaking)',
    active_unit_en TEXT NOT NULL DEFAULT 'UNIT B1.08',
    active_unit_zh TEXT NOT NULL DEFAULT 'HSK3-L2.06',
    unit_progress_en INTEGER NOT NULL DEFAULT 65,
    unit_progress_zh INTEGER NOT NULL DEFAULT 60,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS skill_elo (
    track TEXT NOT NULL,
    skill TEXT NOT NULL,
    display_name TEXT NOT NULL,
    elo_rating REAL NOT NULL,
    matches_played INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (track, skill)
);

CREATE TABLE IF NOT EXISTS srs_cards (
    card_id TEXT PRIMARY KEY,
    track TEXT NOT NULL,
    cefr TEXT NOT NULL,
    level_tag TEXT NOT NULL,
    word TEXT NOT NULL,
    pronunciation TEXT NOT NULL,
    tts_text TEXT NOT NULL,
    example TEXT NOT NULL,
    meaning_id TEXT NOT NULL,
    layman_note TEXT NOT NULL,
    error_tag TEXT NOT NULL,
    stability REAL NOT NULL DEFAULT 1.5,
    difficulty REAL NOT NULL DEFAULT 5.0,
    reps INTEGER NOT NULL DEFAULT 0,
    lapses INTEGER NOT NULL DEFAULT 0,
    interval_days REAL NOT NULL DEFAULT 0.0,
    last_rating TEXT,
    due_at TEXT NOT NULL,
    last_reviewed_at TEXT
);

CREATE TABLE IF NOT EXISTS error_tags (
    track TEXT NOT NULL,
    tag TEXT NOT NULL,
    label TEXT NOT NULL,
    target_tab TEXT NOT NULL,
    layman_fix TEXT NOT NULL,
    occurrences INTEGER NOT NULL DEFAULT 0,
    resolved_count INTEGER NOT NULL DEFAULT 0,
    severity_score REAL NOT NULL DEFAULT 0.0,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY (track, tag)
);

CREATE TABLE IF NOT EXISTS study_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track TEXT NOT NULL,
    activity_type TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL,
    accuracy REAL NOT NULL DEFAULT 100.0,
    elo_delta REAL NOT NULL DEFAULT 0.0,
    study_date TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS daily_goals (
    study_date TEXT NOT NULL,
    track TEXT NOT NULL,
    minutes_done INTEGER NOT NULL DEFAULT 0,
    goal_srs_done INTEGER NOT NULL DEFAULT 0,
    goal_grammar_done INTEGER NOT NULL DEFAULT 0,
    goal_output_done INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (study_date, track)
);

CREATE TABLE IF NOT EXISTS prefetched_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    track TEXT NOT NULL,
    skill TEXT NOT NULL,
    target_elo REAL NOT NULL,
    error_tag TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    consumed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exam_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_id TEXT NOT NULL,
    track TEXT NOT NULL,
    exam_title TEXT NOT NULL,
    headline_score TEXT NOT NULL,
    secondary_score TEXT NOT NULL,
    cefr_equivalent TEXT NOT NULL,
    mcq_correct INTEGER NOT NULL,
    mcq_total INTEGER NOT NULL,
    writing_score_label TEXT NOT NULL,
    duration_sec INTEGER NOT NULL,
    answers_json TEXT NOT NULL,
    review_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def init_db() -> None:
    """Inisialisasi skema penuh & seed kurikulum terverifikasi jika database baru dibuat."""
    now_iso = utc_now_iso()
    today_str = local_today_str()

    with get_db() as conn:
        conn.executescript(SCHEMA_SQL)

        row = conn.execute("SELECT id FROM user_profile WHERE id = 1").fetchone()
        if row is not None:
            _ensure_today_goal_rows(conn, today_str)
            return

        # 1. Seed User Profile
        conn.execute(
            """
            INSERT INTO user_profile (
                id, display_name, active_track, daily_goal_minutes,
                streak_days, last_study_date, created_at
            ) VALUES (1, 'Ihsan', 'en', 30, 12, ?, ?)
            """,
            (today_str, now_iso),
        )

        # 2. Seed Multi-Dimensional Elo Ratings
        initial_skills = [
            ("en", "reading", "Reading Comprehension", 1425.0, 14),
            ("en", "listening", "Listening Academic", 1345.0, 12),
            ("en", "writing", "Writing Task 1 & 2", 1265.0, 10),
            ("en", "speaking", "Speaking Fluency", 1325.0, 9),
            ("en", "lexical", "Academic Lexical Range (AWL)", 1360.0, 15),
            ("zh", "reading", "Pengenalan & Bacaan Hanzi", 1125.0, 12),
            ("zh", "listening", "Listening & Pinyin Nada", 1090.0, 11),
            ("zh", "writing", "Tata Bahasa & Penulisan Hanzi", 1060.0, 9),
            ("zh", "speaking", "Speaking Terintegrasi (HSKK)", 1045.0, 8),
            ("zh", "lexical", "Kosakata Kumulatif CLEC HSK 3.0", 1110.0, 14),
        ]
        conn.executemany(
            """
            INSERT INTO skill_elo (track, skill, display_name, elo_rating, matches_played, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [(t, s, dn, elo, mp, now_iso) for (t, s, dn, elo, mp) in initial_skills],
        )

        # 3. Seed SRS Cards & Error Tags from Official Curriculum JSONs
        past_due = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(microsecond=0).isoformat()
        future_due = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0).isoformat()

        for track in ("en", "zh"):
            cur = load_curriculum(track)
            for idx, card in enumerate(cur.get("srs_cards", [])):
                # 3 kartu pertama langsung jatuh tempo hari ini, sisanya siap sebagai batch tambahan
                due_ts = past_due if idx < 3 else future_due
                conn.execute(
                    """
                    INSERT OR IGNORE INTO srs_cards (
                        card_id, track, cefr, level_tag, word, pronunciation,
                        tts_text, example, meaning_id, layman_note, error_tag,
                        stability, difficulty, reps, lapses, interval_days, due_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        card["card_id"],
                        track,
                        card["cefr"],
                        card["level_tag"],
                        card["word"],
                        card["pronunciation"],
                        card["tts_text"],
                        card["example"],
                        card["meaning_id"],
                        card["layman_note"],
                        card["error_tag"],
                        1.8 if idx < 3 else 3.2,
                        5.2,
                        1 if idx < 3 else 2,
                        1.0 if idx < 3 else 2.0,
                        due_ts,
                    ),
                )

            for idx, et in enumerate(cur.get("error_tags_catalog", [])):
                occ = 3 if idx == 0 else (2 if idx == 1 else 1)
                sev = round(occ * 1.4, 2)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO error_tags (
                        track, tag, label, target_tab, layman_fix,
                        occurrences, resolved_count, severity_score, last_seen_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        track,
                        et["tag"],
                        et["label"],
                        et["target_tab"],
                        et["layman_fix"],
                        occ,
                        sev,
                        now_iso,
                    ),
                )

        # 4. Seed 7-Day Historical Study Logs so Weekly Analytics SVG renders real SQLite data
        today_obj = date.today()
        en_hist = [(22, 78.0), (30, 81.0), (25, 80.0), (35, 84.0), (18, 79.0), (35, 86.0), (20, 84.0)]
        zh_hist = [(25, 76.0), (20, 79.0), (30, 82.0), (28, 80.0), (35, 85.0), (25, 83.0), (18, 82.0)]

        for offset in range(6, -1, -1):
            d_str = (today_obj - timedelta(days=offset)).isoformat()
            idx = 6 - offset
            en_min, en_acc = en_hist[idx]
            zh_min, zh_acc = zh_hist[idx]
            conn.execute(
                """
                INSERT INTO study_logs (track, activity_type, duration_minutes, accuracy, elo_delta, study_date, created_at)
                VALUES ('en', 'grammar', ?, ?, 4.5, ?, ?)
                """,
                (en_min, en_acc, d_str, now_iso),
            )
            conn.execute(
                """
                INSERT INTO study_logs (track, activity_type, duration_minutes, accuracy, elo_delta, study_date, created_at)
                VALUES ('zh', 'grammar', ?, ?, 4.0, ?, ?)
                """,
                (zh_min, zh_acc, d_str, now_iso),
            )

        # 5. Seed Today's Daily Goal Status
        conn.execute(
            """
            INSERT OR REPLACE INTO daily_goals (study_date, track, minutes_done, goal_srs_done, goal_grammar_done, goal_output_done)
            VALUES (?, 'en', 20, 0, 1, 0)
            """,
            (today_str,),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO daily_goals (study_date, track, minutes_done, goal_srs_done, goal_grammar_done, goal_output_done)
            VALUES (?, 'zh', 18, 0, 1, 0)
            """,
            (today_str,),
        )


def _ensure_today_goal_rows(conn: sqlite3.Connection, today_str: str) -> None:
    for track in ("en", "zh"):
        conn.execute(
            """
            INSERT OR IGNORE INTO daily_goals (study_date, track, minutes_done, goal_srs_done, goal_grammar_done, goal_output_done)
            VALUES (?, ?, 0, 0, 0, 0)
            """,
            (today_str, track),
        )
