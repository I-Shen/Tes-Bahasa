"""
Mesin Adaptif Lexxora: Elo Skill Rating + Spaced Repetition FSRS-lite + Error Tagging
=====================================================================================
Mengkalibrasi tingkat kemahiran pengguna secara presisi terhadap:
- English: CEFR A1-C2, ETS TOEFL iBT 2026 (Band 1.0-6.0 & 0-120), IELTS Academic (0-9.0)
- Mandarin: CLEC HSK 3.0 Resmi 3 Tahap / Level 1-9 (Kuota Hanzi, Kosakata, Grammar)
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.database import load_curriculum, local_today_str, utc_now_iso


def map_english_elo(elo: float) -> Dict[str, Any]:
    """Konversi Elo ke CEFR, TOEFL iBT 2026 Dual Score, dan IELTS Academic."""
    cur = load_curriculum("en")
    matched = cur["cefr_elo_bands"][0]
    for band in cur["cefr_elo_bands"]:
        if band["elo_min"] <= elo <= band["elo_max"]:
            matched = band
            break
        if elo > band["elo_max"]:
            matched = band

    # Interpolasi halus untuk skor IELTS (0.5 step) dan TOEFL 2026 Band (0.5 step)
    clamped = max(850.0, min(1850.0, elo))
    norm = (clamped - 850.0) / 1000.0  # 0.0 .. 1.0

    ielts_raw = 2.5 + norm * 6.5
    ielts_band = round(ielts_raw * 2.0) / 2.0

    toefl_band_raw = 1.0 + norm * 5.0
    toefl_band = round(toefl_band_raw * 2.0) / 2.0
    toefl_band_key = f"{toefl_band:.1f}"
    band_map = cur["rubrics"]["toefl_ibt_2026"]["band_to_120"]
    toefl_120 = band_map.get(toefl_band_key, int(round(norm * 116)))

    pct = int(max(12, min(98, round(((clamped - 850.0) / 950.0) * 100))))
    return {
        "cefr": matched["cefr"],
        "ielts_band": f"{ielts_band:.1f}",
        "toefl_2026_band": f"{toefl_band:.1f}",
        "toefl_120": toefl_120,
        "can_do_id": matched["can_do_id"],
        "pct": pct,
        "summary_label": f"CEFR {matched['cefr']} • IELTS {ielts_band:.1f}",
        "overall_tag": f"CEFR {matched['cefr']} (IELTS {ielts_band:.1f} / TOEFL {toefl_band:.1f})",
    }


def map_mandarin_elo(elo: float) -> Dict[str, Any]:
    """Konversi Elo ke Level CLEC HSK 3.0 Resmi (Level 1-9) beserta estimasi penguasaan Hanzi."""
    cur = load_curriculum("zh")
    quotas = cur["hsk30_official_quotas"]
    matched = quotas[0]
    for q in quotas:
        if q["elo_min"] <= elo <= q["elo_max"]:
            matched = q
            break
        if elo > q["elo_max"]:
            matched = q

    lvl = matched["level"]
    span = max(1.0, float(matched["elo_max"] - matched["elo_min"]))
    in_level_ratio = max(0.0, min(1.0, (elo - matched["elo_min"]) / span))
    plus = "+" if in_level_ratio >= 0.62 and lvl < 9 else ""

    prev_hanzi = quotas[lvl - 2]["hanzi_recog_cum"] if lvl > 1 else 80
    est_hanzi = int(round(prev_hanzi + (matched["hanzi_recog_cum"] - prev_hanzi) * in_level_ratio))
    next_target_quota = quotas[min(8, lvl)]  # Target level berikutnya

    clamped = max(850.0, min(1980.0, elo))
    pct = int(max(15, min(98, round(((clamped - 850.0) / 1100.0) * 100))))

    return {
        "hsk_level": lvl,
        "level_label": f"HSK 3.0 Level {lvl}{plus}",
        "stage": matched["stage"],
        "est_hanzi": est_hanzi,
        "target_hanzi": next_target_quota["hanzi_recog_cum"],
        "vocab_quota": matched["vocab_cum"],
        "grammar_quota": matched["grammar_cum"],
        "can_do_id": matched["can_do_id"],
        "pct": pct,
        "summary_label": f"HSK 3.0 Level {lvl}{plus}",
        "overall_tag": f"HSK 3.0 Level {lvl}{plus}",
    }


def update_skill_elo(
    conn: sqlite3.Connection,
    track: str,
    skill: str,
    item_elo: float,
    score_0_to_1: float,
) -> Tuple[float, float]:
    """Perbarui rating Elo untuk dimensi skill spesifik. Mengembalikan (new_elo, delta)."""
    row = conn.execute(
        "SELECT elo_rating, matches_played FROM skill_elo WHERE track = ? AND skill = ?",
        (track, skill),
    ).fetchone()
    if row is None:
        current_elo = 1200.0
        matches = 0
    else:
        current_elo = float(row["elo_rating"])
        matches = int(row["matches_played"])

    expected = 1.0 / (1.0 + (10.0 ** ((item_elo - current_elo) / 400.0)))
    k_factor = 28.0 if matches < 15 else 18.0
    delta = round(k_factor * (max(0.0, min(1.0, score_0_to_1)) - expected), 2)
    new_elo = round(max(820.0, min(2150.0, current_elo + delta)), 2)

    conn.execute(
        """
        UPDATE skill_elo
        SET elo_rating = ?, matches_played = matches_played + 1, updated_at = ?
        WHERE track = ? AND skill = ?
        """,
        (new_elo, utc_now_iso(), track, skill),
    )
    return new_elo, delta


def record_error_signal(
    conn: sqlite3.Connection,
    track: str,
    error_tag: str,
    is_mistake: bool,
) -> None:
    """Naikkan bobot prioritas error_tag saat salah, atau kurangi saat berhasil dijawab tepat."""
    if not error_tag:
        return
    row = conn.execute(
        "SELECT occurrences, resolved_count, severity_score FROM error_tags WHERE track = ? AND tag = ?",
        (track, error_tag),
    ).fetchone()
    if row is None:
        return

    now_iso = utc_now_iso()
    if is_mistake:
        new_occ = int(row["occurrences"]) + 1
        new_sev = round(min(15.0, float(row["severity_score"]) + 1.65), 2)
        conn.execute(
            """
            UPDATE error_tags
            SET occurrences = ?, severity_score = ?, last_seen_at = ?
            WHERE track = ? AND tag = ?
            """,
            (new_occ, new_sev, now_iso, track, error_tag),
        )
    else:
        new_res = int(row["resolved_count"]) + 1
        new_sev = round(max(0.3, float(row["severity_score"]) * 0.72), 2)
        conn.execute(
            """
            UPDATE error_tags
            SET resolved_count = ?, severity_score = ?, last_seen_at = ?
            WHERE track = ? AND tag = ?
            """,
            (new_res, new_sev, now_iso, track, error_tag),
        )


def log_study_activity(
    conn: sqlite3.Connection,
    track: str,
    activity_type: str,
    duration_minutes: int,
    accuracy: float,
    elo_delta: float = 0.0,
    goal_key: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    """Catat aktivitas belajar ke study_logs, perbarui daily_goals & streak pengguna."""
    today_str = local_today_str()
    now_iso = utc_now_iso()

    conn.execute(
        """
        INSERT INTO study_logs (
            track, activity_type, duration_minutes, accuracy,
            elo_delta, study_date, details_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            track,
            activity_type,
            max(1, int(duration_minutes)),
            round(float(accuracy), 1),
            round(float(elo_delta), 2),
            today_str,
            json.dumps(details or {}, ensure_ascii=False),
            now_iso,
        ),
    )

    conn.execute(
        """
        INSERT OR IGNORE INTO daily_goals (
            study_date, track, minutes_done, goal_srs_done, goal_grammar_done, goal_output_done
        ) VALUES (?, ?, 0, 0, 0, 0)
        """,
        (today_str, track),
    )

    col_sql = ""
    if goal_key == "srs":
        col_sql = ", goal_srs_done = 1"
    elif goal_key == "grammar":
        col_sql = ", goal_grammar_done = 1"
    elif goal_key == "output":
        col_sql = ", goal_output_done = 1"

    conn.execute(
        f"""
        UPDATE daily_goals
        SET minutes_done = minutes_done + ? {col_sql}
        WHERE study_date = ? AND track = ?
        """,
        (max(1, int(duration_minutes)), today_str, track),
    )

    # Update streak jika berganti hari
    prof = conn.execute("SELECT last_study_date, streak_days FROM user_profile WHERE id = 1").fetchone()
    if prof:
        last_d = prof["last_study_date"]
        streak = int(prof["streak_days"])
        if last_d != today_str:
            yesterday_str = (date.today() - timedelta(days=1)).isoformat()
            streak = (streak + 1) if last_d == yesterday_str else 1
            conn.execute(
                "UPDATE user_profile SET last_study_date = ?, streak_days = ? WHERE id = 1",
                (today_str, streak),
            )


# =============================================================================
# FSRS-LITE SPACED REPETITION ENGINE
# =============================================================================
FSRS_GRADE_MAP = {
    "again": 1,
    "hard": 2,
    "good": 3,
    "easy": 4,
}


def preview_fsrs_intervals(stability: float, difficulty: float) -> Dict[str, str]:
    """Hitung label interval berikutnya untuk keempat tombol kartu SRS."""
    s = max(0.2, float(stability))
    d = max(1.0, min(10.0, float(difficulty)))
    hard_d = max(1, int(round(max(1.0, s * 0.85))))
    good_d = max(hard_d + 1, int(round(s * (1.45 + (10.0 - d) * 0.12))))
    easy_d = max(good_d + 2, int(round(s * (2.35 + (10.0 - d) * 0.22))))
    return {
        "again": "< 10 menit",
        "hard": f"{hard_d} hari",
        "good": f"{good_d} hari",
        "easy": f"{easy_d} hari",
    }


def apply_fsrs_review(
    conn: sqlite3.Connection,
    card_id: str,
    rating: str,
) -> Dict[str, Any]:
    """Terapkan algoritma FSRS-lite pada kartu SRS dan perbarui Elo Lexical."""
    rating = rating.lower().strip()
    if rating not in FSRS_GRADE_MAP:
        raise ValueError(f"Rating SRS tidak valid: {rating}")

    card = conn.execute("SELECT * FROM srs_cards WHERE card_id = ?", (card_id,)).fetchone()
    if card is None:
        raise KeyError(f"Kartu SRS tidak ditemukan: {card_id}")

    grade = FSRS_GRADE_MAP[rating]
    old_s = max(0.2, float(card["stability"]))
    old_d = max(1.0, min(10.0, float(card["difficulty"])))
    reps = int(card["reps"])
    lapses = int(card["lapses"])
    track = card["track"]
    now = datetime.now(timezone.utc).replace(microsecond=0)

    # Update Difficulty D' (1.0 mudah .. 10.0 sulit)
    new_d = round(max(1.0, min(10.0, old_d - 0.65 * (grade - 3))), 2)

    if grade == 1:  # Again (Lupa / Ulangi segera)
        new_s = round(max(0.25, old_s * 0.42), 2)
        interval_days = 0.007  # ~10 menit; jadwalkan ulang 12 jam agar sesi ini bisa tuntas bersih atau ulang
        due_dt = now + timedelta(hours=6)
        lapses += 1
        elo_score = 0.15
        is_mistake = True
    elif grade == 2:  # Hard
        new_s = round(max(1.0, old_s * 1.18), 2)
        interval_days = float(max(1, int(round(new_s * 0.85))))
        due_dt = now + timedelta(days=interval_days)
        reps += 1
        elo_score = 0.55
        is_mistake = False
    elif grade == 3:  # Good
        growth = 1.45 + (10.0 - new_d) * 0.12
        new_s = round(max(2.2, old_s * growth), 2)
        interval_days = float(max(2, int(round(new_s))))
        due_dt = now + timedelta(days=interval_days)
        reps += 1
        elo_score = 0.85
        is_mistake = False
    else:  # Easy
        growth = 2.35 + (10.0 - new_d) * 0.22
        new_s = round(max(4.5, old_s * growth), 2)
        interval_days = float(max(5, int(round(new_s * 1.25))))
        due_dt = now + timedelta(days=interval_days)
        reps += 1
        elo_score = 1.0
        is_mistake = False

    conn.execute(
        """
        UPDATE srs_cards
        SET stability = ?, difficulty = ?, reps = ?, lapses = ?,
            interval_days = ?, last_rating = ?, due_at = ?, last_reviewed_at = ?
        WHERE card_id = ?
        """,
        (
            new_s,
            new_d,
            reps,
            lapses,
            interval_days,
            rating,
            due_dt.isoformat(),
            now.isoformat(),
            card_id,
        ),
    )

    new_elo, delta = update_skill_elo(conn, track, "lexical", 1360.0 if track == "en" else 1130.0, elo_score)
    record_error_signal(conn, track, card["error_tag"], is_mistake=is_mistake)

    remaining = conn.execute(
        "SELECT COUNT(*) AS cnt FROM srs_cards WHERE track = ? AND due_at <= ?",
        (track, now.isoformat()),
    ).fetchone()["cnt"]

    log_study_activity(
        conn,
        track=track,
        activity_type="srs",
        duration_minutes=1,
        accuracy=100.0 if grade >= 3 else (65.0 if grade == 2 else 25.0),
        elo_delta=delta,
        goal_key="srs" if remaining == 0 else None,
        details={"card_id": card_id, "rating": rating, "interval_days": interval_days},
    )

    return {
        "card_id": card_id,
        "rating": rating,
        "new_stability": new_s,
        "new_difficulty": new_d,
        "interval_days": interval_days,
        "due_at": due_dt.isoformat(),
        "remaining_due": int(remaining),
        "new_lexical_elo": new_elo,
    }


def unlock_extra_srs_batch(conn: sqlite3.Connection, track: str, limit: int = 3) -> int:
    """Majukan jadwal jatuh tempo hingga 3 kartu berikutnya untuk sesi latihan ekstra."""
    past_iso = (datetime.now(timezone.utc) - timedelta(minutes=5)).replace(microsecond=0).isoformat()
    rows = conn.execute(
        """
        SELECT card_id FROM srs_cards
        WHERE track = ?
        ORDER BY due_at ASC, reps ASC
        LIMIT ?
        """,
        (track, limit),
    ).fetchall()
    for r in rows:
        conn.execute("UPDATE srs_cards SET due_at = ? WHERE card_id = ?", (past_iso, r["card_id"]))
    return len(rows)


def build_adaptive_recommendations(conn: sqlite3.Connection, track: str) -> List[Dict[str, Any]]:
    """Susun daftar rekomendasi latihan adaptif dari error_tags terlemah + antrean SRS."""
    now_iso = utc_now_iso()
    due_cnt = conn.execute(
        "SELECT COUNT(*) AS cnt FROM srs_cards WHERE track = ? AND due_at <= ?",
        (track, now_iso),
    ).fetchone()["cnt"]

    weak_tags = conn.execute(
        """
        SELECT tag, label, target_tab, occurrences, severity_score
        FROM error_tags
        WHERE track = ?
        ORDER BY severity_score DESC, occurrences DESC
        LIMIT 3
        """,
        (track,),
    ).fetchall()

    recs: List[Dict[str, Any]] = []
    if weak_tags:
        top = weak_tags[0]
        recs.append(
            {
                "title": f"Perbaikan Prioritas: {top['label']}",
                "tag": f"Kelemahan Terdeteksi ({top['occurrences']}x)",
                "duration": "6 mnt",
                "targetTab": top["target_tab"],
                "errorTag": top["tag"],
            }
        )

    if due_cnt > 0:
        deck_hint = "AWL Sublist 1-4" if track == "en" else "Hanzi + Pinyin + Komponen"
        recs.append(
            {
                "title": f"{due_cnt} Kartu Kosakata Jatuh Tempo ({deck_hint})",
                "tag": "Jadwal FSRS Hari Ini",
                "duration": f"{max(3, due_cnt + 1)} mnt",
                "targetTab": "srs",
                "errorTag": "srs_due",
            }
        )

    # Tambahkan latihan produktif (Writing / Listening / Reading) dari kelemahan berikutnya
    used_tabs = {r["targetTab"] for r in recs}
    for wt in weak_tags[1:]:
        if len(recs) >= 3:
            break
        tab = wt["target_tab"] if wt["target_tab"] not in used_tabs else "writing"
        used_tabs.add(tab)
        recs.append(
            {
                "title": wt["label"],
                "tag": "Kalibrasi Elo Adaptif",
                "duration": "8 mnt" if tab == "writing" else "5 mnt",
                "targetTab": tab,
                "errorTag": wt["tag"],
            }
        )

    if len(recs) < 3:
        recs.append(
            {
                "title": (
                    "Latihan Menulis Pendek: Kuliah Daring vs Tatap Muka"
                    if track == "en"
                    else "Latihan Menyusun Kalimat Rencana HSK 3.0 (先……然后……)"
                ),
                "tag": "TOEFL / IELTS Rubric" if track == "en" else "Silabus CLEC HSK 2-3",
                "duration": "10 mnt",
                "targetTab": "writing",
                "errorTag": "output_practice",
            }
        )

    return recs[:3]
