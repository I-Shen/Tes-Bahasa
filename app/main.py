"""
Lexxora v3.0 — FastAPI Production Server
========================================
Menyajikan Zero-CDN Editorial Frontend dan seluruh REST API offline:
- /api/health             : Telemetri real-time GPU llama-server, CPU Piper/Whisper, & SQLite
- /api/bootstrap          : Data penuh Dashboard, Learning Studio, SRS FSRS, & CBT Exams
- /api/track              : Ganti active track (English <-> Mandarin HSK 3.0)
- /api/srs/review         : Penjadwalan kartu FSRS-lite + update Elo Lexical
- /api/srs/extra-batch    : Muat batch kosakata tambahan dari kurikulum resmi
- /api/practice/check     : Evaluasi soal Grammar/Listening/Reading + update Elo & Error Tags
- /api/writing/evaluate   : Penilaian rubrik resmi (Qwen GGUF JSON Schema + Zero-Jargon)
- /api/audio/tts          : Pemutaran pelafalan & soal Listening via Piper ONNX CPU
- /api/audio/stt          : Transkripsi mikrofon Speaking via faster-whisper CPU int8 + evaluasi
- /api/exams/submit       : Penilaian penuh CBT Mock Exam (TOEFL iBT 2026, IELTS, CLEC HSK 3.0)
"""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.adaptive_engine import (
    apply_fsrs_review,
    build_adaptive_recommendations,
    log_study_activity,
    map_english_elo,
    map_mandarin_elo,
    preview_fsrs_intervals,
    record_error_signal,
    unlock_extra_srs_batch,
    update_skill_elo,
)
from app.audio_service import (
    check_audio_models_status,
    synthesize_speech_wav,
    transcribe_and_analyze_speaking,
)
from app.config import STATIC_DIR, ensure_runtime_dirs
from app.database import get_db, init_db, load_curriculum, local_today_str, utc_now_iso
from app.llm_service import (
    check_llama_health,
    evaluate_writing_submission,
    maybe_start_llama_server,
    stop_llama_server,
    trigger_background_prefetch,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_runtime_dirs()
    init_db()
    if os.environ.get("LEXXORA_AUTOSTART_LLAMA", "1") == "1":
        maybe_start_llama_server()
    yield
    stop_llama_server()


app = FastAPI(
    title="Lexxora Offline Language Learning & Examination Platform",
    version="3.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# =============================================================================
# PYDANTIC REQUEST SCHEMAS
# =============================================================================
class TrackSwitchRequest(BaseModel):
    track: str = Field(..., pattern="^(en|zh)$")


class SrsReviewRequest(BaseModel):
    card_id: str
    rating: str = Field(..., pattern="^(again|hard|good|easy)$")


class ExtraBatchRequest(BaseModel):
    track: str = Field(..., pattern="^(en|zh)$")
    limit: int = Field(default=3, ge=1, le=10)


class PracticeCheckRequest(BaseModel):
    track: str = Field(..., pattern="^(en|zh)$")
    skill: str = Field(..., pattern="^(grammar|listening|reading)$")
    item_id: str
    is_correct: bool
    error_tag: str = ""
    item_elo: float = 1320.0


class WritingEvalRequest(BaseModel):
    track: str = Field(..., pattern="^(en|zh)$")
    prompt_text: str
    user_text: str = Field(..., min_length=3, max_length=4000)


class TtsRequest(BaseModel):
    track: str = Field(..., pattern="^(en|zh)$")
    text: str = Field(..., min_length=1, max_length=1500)
    speed: str = Field(default="1.0x", pattern="^(0\\.85x|1\\.0x)$")


class SpeakingTextFallbackRequest(BaseModel):
    track: str = Field(..., pattern="^(en|zh)$")
    prompt_text: str
    transcript_text: str = Field(..., min_length=2, max_length=2000)


class ExamSubmitRequest(BaseModel):
    exam_id: str = Field(..., pattern="^(toefl|ielts|hsk3)$")
    duration_sec: int = Field(default=300, ge=1)
    answers: Dict[str, Any] = Field(default_factory=dict)


# =============================================================================
# HELPER: BUILD FULL BOOTSTRAP PAYLOAD FROM SQLITE + VERIFIED CURRICULUM
# =============================================================================
def _build_bootstrap_payload(track_override: Optional[str] = None) -> Dict[str, Any]:
    today_str = local_today_str()
    now_iso = utc_now_iso()

    with get_db() as conn:
        prof = conn.execute("SELECT * FROM user_profile WHERE id = 1").fetchone()
        track = track_override if track_override in ("en", "zh") else prof["active_track"]
        cur = load_curriculum(track)

        # 1. Skill Elo & Proficiency Breakdown
        elo_rows = conn.execute(
            "SELECT skill, display_name, elo_rating, matches_played FROM skill_elo WHERE track = ?",
            (track,),
        ).fetchall()
        elo_by_skill = {r["skill"]: float(r["elo_rating"]) for r in elo_rows}
        avg_elo = sum(elo_by_skill.values()) / max(1, len(elo_by_skill))

        overall_mapped = map_english_elo(avg_elo) if track == "en" else map_mandarin_elo(avg_elo)

        skills_ui: List[Dict[str, Any]] = []
        ordered_keys = ["reading", "listening", "writing", "speaking", "lexical"]
        row_lookup = {r["skill"]: r for r in elo_rows}
        for sk in ordered_keys:
            if sk not in row_lookup:
                continue
            r = row_lookup[sk]
            sk_elo = float(r["elo_rating"])
            if track == "en":
                m = map_english_elo(sk_elo)
                lvl_str = m["summary_label"]
                name_str = r["display_name"]
                pct = m["pct"]
            else:
                m = map_mandarin_elo(sk_elo)
                lvl_str = m["summary_label"]
                name_str = (
                    f"Pengenalan Hanzi ({m['est_hanzi']}/{m['target_hanzi']})"
                    if sk == "reading"
                    else r["display_name"]
                )
                pct = m["pct"]
            skills_ui.append(
                {
                    "skill": sk,
                    "name": name_str,
                    "elo": round(sk_elo, 1),
                    "level": lvl_str,
                    "pct": pct,
                }
            )

        # 2. Daily Goals & Streak
        goal_row = conn.execute(
            "SELECT * FROM daily_goals WHERE study_date = ? AND track = ?",
            (today_str, track),
        ).fetchone()
        mins_done = int(goal_row["minutes_done"]) if goal_row else 0
        goals_done = {
            "srs": bool(goal_row["goal_srs_done"]) if goal_row else False,
            "grammar": bool(goal_row["goal_grammar_done"]) if goal_row else False,
            "output": bool(goal_row["goal_output_done"]) if goal_row else False,
        }

        # 3. 7-Day Weekly Analytics from study_logs
        day_labels = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
        today_obj = date.today()
        weekly_points: List[Dict[str, Any]] = []
        total_week_min = 0
        acc_weighted_sum = 0.0
        for offset in range(6, -1, -1):
            d_obj = today_obj - timedelta(days=offset)
            d_str = d_obj.isoformat()
            agg = conn.execute(
                """
                SELECT COALESCE(SUM(duration_minutes), 0) AS mins,
                       COALESCE(AVG(accuracy), 0) AS avg_acc
                FROM study_logs
                WHERE track = ? AND study_date = ?
                """,
                (track, d_str),
            ).fetchone()
            m_val = int(agg["mins"])
            a_val = round(float(agg["avg_acc"]), 1) if m_val > 0 else 0.0
            total_week_min += m_val
            acc_weighted_sum += a_val * m_val
            weekly_points.append(
                {
                    "date": d_str,
                    "day": day_labels[d_obj.weekday()],
                    "minutes": m_val,
                    "accuracy": a_val,
                    "is_today": offset == 0,
                }
            )
        weekly_accuracy = int(round(acc_weighted_sum / total_week_min)) if total_week_min > 0 else 82

        # 4. Due SRS Queue + Interval Previews
        due_rows = conn.execute(
            """
            SELECT * FROM srs_cards
            WHERE track = ? AND due_at <= ?
            ORDER BY due_at ASC
            """,
            (track, now_iso),
        ).fetchall()
        srs_queue: List[Dict[str, Any]] = []
        for c in due_rows:
            srs_queue.append(
                {
                    "card_id": c["card_id"],
                    "level": c["level_tag"],
                    "word": c["word"],
                    "pron": c["pronunciation"],
                    "tts_text": c["tts_text"],
                    "example": c["example"],
                    "meaning": c["meaning_id"],
                    "note": c["layman_note"],
                    "stability": c["stability"],
                    "difficulty": c["difficulty"],
                    "intervals": preview_fsrs_intervals(c["stability"], c["difficulty"]),
                }
            )

        # 5. Adaptive Recommendations
        recommended = build_adaptive_recommendations(conn, track)

        # 6. Continue Learning Active Micro-Unit
        units = cur.get("micro_units", [])
        active_code = prof["active_unit_en"] if track == "en" else prof["active_unit_zh"]
        active_unit = next((u for u in units if u["unit_code"] == active_code), units[0])
        unit_pct = int(prof["unit_progress_en"] if track == "en" else prof["unit_progress_zh"])

        # 7. Grammar Lessons (sertakan soal AI pre-fetched jika tersedia)
        grammar_lessons = list(cur.get("grammar_lessons", []))
        pref_row = conn.execute(
            """
            SELECT id, error_tag, payload_json FROM prefetched_questions
            WHERE track = ? AND skill = 'grammar' AND consumed = 0
            ORDER BY id DESC LIMIT 1
            """,
            (track,),
        ).fetchone()
        if pref_row:
            try:
                p_obj = json.loads(pref_row["payload_json"])
                p_obj["lesson_id"] = f"prefetch_{pref_row['id']}"
                p_obj["error_tag"] = pref_row["error_tag"]
                p_obj["elo_difficulty"] = round(avg_elo, 0)
                p_obj["is_prefetched_ai"] = True
                grammar_lessons.append(p_obj)
            except Exception:
                pass

        # 8. Recent Exam Attempts
        recent_exams = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, exam_id, exam_title, headline_score, secondary_score,
                       cefr_equivalent, mcq_correct, mcq_total, duration_sec, created_at
                FROM exam_attempts
                ORDER BY id DESC LIMIT 5
                """
            ).fetchall()
        ]

    # Kumpulkan semua paket ujian dari kedua track agar halaman Mock Exams selalu menampilkan ketiganya
    en_cur = load_curriculum("en")
    zh_cur = load_curriculum("zh")
    all_exams = {}
    all_exams.update(en_cur.get("mock_exams", {}))
    all_exams.update(zh_cur.get("mock_exams", {}))

    if track == "en":
        kicker = "English Certification Track • ETS TOEFL iBT 2026 / IELTS / CEFR"
        welcome_title = f"Selamat aktif belajar, {prof['display_name']}. Mari perkuat kemahiran menuju CEFR B2."
        welcome_sub = (
            f"Target aktif: {prof['target_en_label']}. "
            f"Estimasi saat ini: {overall_mapped['overall_tag']} — latihan hari ini difokuskan pada area kelemahan utamamu."
        )
        upcoming = [
            {"id": "toefl", "name": "ETS TOEFL iBT (2026 Format) CBT", "meta": "15 mnt • Band 1.0-6.0 & Skor 0-120"},
            {"id": "ielts", "name": "IELTS Academic Reading, Listening & Task 2", "meta": "18 mnt • Public Band Rubric 0-9.0"},
        ]
        srs_deck_name = "Academic Word List (Coxhead) & High-Utility Exam Vocabulary"
    else:
        kicker = "Mandarin Certification Track • Official CLEC HSK 3.0 (Levels 1-9)"
        welcome_title = (
            f"Selamat aktif belajar, {prof['display_name']}. "
            f"Mari lanjutkan penguatan {overall_mapped['level_label']} menuju target lulus Level 3."
        )
        welcome_sub = (
            f"Target aktif: {prof['target_zh_label']}. "
            "Fokus hari ini: urutan keterangan waktu, pembacaan tanpa Pinyin, dan pembedaan huruf Hanzi kembar."
        )
        upcoming = [
            {"id": "hsk3", "name": "CLEC HSK 3.0 Level 3 Official CBT", "meta": "15 mnt • Tanpa Pinyin + Listening Sekali Putar"},
        ]
        srs_deck_name = "CLEC HSK 3.0 Official Cumulative Vocabulary (Hanzi + Pinyin + Komponen)"

    return {
        "track": track,
        "profile": {
            "display_name": prof["display_name"],
            "streak_days": int(prof["streak_days"]),
            "daily_goal_minutes": int(prof["daily_goal_minutes"]),
            "minutes_done_today": mins_done,
            "goals_done": goals_done,
        },
        "dashboard": {
            "kicker": kicker,
            "welcomeTitle": welcome_title,
            "welcomeSub": welcome_sub,
            "overallTag": overall_mapped["overall_tag"],
            "canDoSummary": overall_mapped["can_do_id"],
            "continueUnit": {
                "unitCode": active_unit["unit_code"],
                "moduleType": active_unit["module_type"],
                "title": active_unit["title"],
                "description": active_unit["description"],
                "progressPct": unit_pct,
                "targetTab": active_unit.get("target_tab", "grammar"),
            },
            "recommended": recommended,
            "weeklyAnalytics": {
                "days": weekly_points,
                "totalMinutes": total_week_min,
                "averageAccuracy": weekly_accuracy,
            },
            "skills": skills_ui,
            "upcomingExams": upcoming,
        },
        "studio": {
            "srsDeckName": srs_deck_name,
            "srsCards": srs_queue,
            "grammarLessons": grammar_lessons,
            "listeningExercises": cur.get("listening_exercises", []),
            "readingExercises": cur.get("reading_exercises", []),
            "writingPrompts": cur.get("writing_prompts", []),
            "speakingPrompts": cur.get("speaking_prompts", []),
            "syllabusQuotas": (
                cur.get("cefr_elo_bands", [])
                if track == "en"
                else cur.get("hsk30_official_quotas", [])
            ),
        },
        "exams": {
            "catalog": all_exams,
            "recentAttempts": recent_exams,
        },
    }


# =============================================================================
# ROUTES
# =============================================================================
@app.get("/", include_in_schema=False)
async def serve_spa_root():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Frontend static/index.html belum tersedia.")
    return FileResponse(str(index_file))


@app.get("/api/health")
async def api_health():
    llama_status = await check_llama_health()
    audio_status = check_audio_models_status()
    with get_db() as conn:
        srs_total = conn.execute("SELECT COUNT(*) AS c FROM srs_cards").fetchone()["c"]
        exams_done = conn.execute("SELECT COUNT(*) AS c FROM exam_attempts").fetchone()["c"]

    return {
        "status": "ok",
        "app": "Lexxora v3.0",
        "zero_cdn": True,
        "llm_gpu": llama_status,
        "audio_cpu": audio_status,
        "database": {
            "ready": True,
            "total_srs_cards": int(srs_total),
            "exam_attempts_logged": int(exams_done),
        },
    }


@app.get("/api/bootstrap")
async def api_bootstrap(track: Optional[str] = Query(default=None, pattern="^(en|zh)$")):
    payload = _build_bootstrap_payload(track_override=track)
    payload["runtime"] = {
        "llm_gpu": await check_llama_health(),
        "audio_cpu": check_audio_models_status(),
    }
    return payload


@app.post("/api/track")
async def api_switch_track(req: TrackSwitchRequest):
    with get_db() as conn:
        conn.execute("UPDATE user_profile SET active_track = ? WHERE id = 1", (req.track,))
    payload = _build_bootstrap_payload(track_override=req.track)
    payload["runtime"] = {
        "llm_gpu": await check_llama_health(),
        "audio_cpu": check_audio_models_status(),
    }
    return payload


@app.post("/api/srs/review")
async def api_srs_review(req: SrsReviewRequest):
    with get_db() as conn:
        try:
            review_res = apply_fsrs_review(conn, req.card_id, req.rating)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        track = conn.execute("SELECT track FROM srs_cards WHERE card_id = ?", (req.card_id,)).fetchone()["track"]

    return {
        "review": review_res,
        "bootstrap": _build_bootstrap_payload(track_override=track),
    }


@app.post("/api/srs/extra-batch")
async def api_srs_extra_batch(req: ExtraBatchRequest):
    with get_db() as conn:
        unlocked = unlock_extra_srs_batch(conn, req.track, limit=req.limit)
    return {
        "unlocked_count": unlocked,
        "bootstrap": _build_bootstrap_payload(track_override=req.track),
    }


@app.post("/api/practice/check")
async def api_practice_check(req: PracticeCheckRequest):
    elo_skill = "reading" if req.skill in ("reading", "grammar") else "listening"
    score = 1.0 if req.is_correct else 0.1

    with get_db() as conn:
        new_elo, delta = update_skill_elo(conn, req.track, elo_skill, req.item_elo, score)
        record_error_signal(conn, req.track, req.error_tag, is_mistake=(not req.is_correct))
        log_study_activity(
            conn,
            track=req.track,
            activity_type=req.skill,
            duration_minutes=3,
            accuracy=100.0 if req.is_correct else 35.0,
            elo_delta=delta,
            goal_key="grammar" if (req.skill == "grammar" and req.is_correct) else None,
            details={"item_id": req.item_id, "is_correct": req.is_correct},
        )
        if req.item_id.startswith("prefetch_"):
            pf_id = req.item_id.replace("prefetch_", "")
            if pf_id.isdigit():
                conn.execute("UPDATE prefetched_questions SET consumed = 1 WHERE id = ?", (int(pf_id),))

        if req.is_correct:
            col = "unit_progress_en" if req.track == "en" else "unit_progress_zh"
            conn.execute(f"UPDATE user_profile SET {col} = MIN(100, {col} + 10) WHERE id = 1")

    if not req.is_correct and req.error_tag:
        trigger_background_prefetch(req.track, new_elo, req.error_tag)

    return {
        "skill": elo_skill,
        "new_elo": new_elo,
        "elo_delta": delta,
        "bootstrap": _build_bootstrap_payload(track_override=req.track),
    }


@app.post("/api/writing/evaluate")
async def api_evaluate_writing(req: WritingEvalRequest):
    with get_db() as conn:
        row = conn.execute(
            "SELECT elo_rating FROM skill_elo WHERE track = ? AND skill = 'writing'",
            (req.track,),
        ).fetchone()
        user_elo = float(row["elo_rating"]) if row else 1250.0

    evaluation = await evaluate_writing_submission(
        track=req.track,
        prompt_text=req.prompt_text,
        user_text=req.user_text,
        user_elo=user_elo,
    )

    norm_score = float(evaluation.get("normalized_score", 0.72))
    det_tag = evaluation.get("detected_error_tag", "")

    with get_db() as conn:
        new_elo, delta = update_skill_elo(conn, req.track, "writing", user_elo, norm_score)
        record_error_signal(conn, req.track, det_tag, is_mistake=(norm_score < 0.78))
        log_study_activity(
            conn,
            track=req.track,
            activity_type="writing",
            duration_minutes=5,
            accuracy=round(norm_score * 100.0, 1),
            elo_delta=delta,
            goal_key="output",
            details={"headline": evaluation.get("estimated_score_headline", "")},
        )

    if det_tag:
        trigger_background_prefetch(req.track, new_elo, det_tag)

    return {
        "evaluation": evaluation,
        "new_writing_elo": new_elo,
        "elo_delta": delta,
        "bootstrap": _build_bootstrap_payload(track_override=req.track),
    }


@app.post("/api/audio/tts")
async def api_audio_tts_post(req: TtsRequest):
    wav_path, engine, duration = synthesize_speech_wav(req.track, req.text, req.speed)
    return FileResponse(
        path=str(wav_path),
        media_type="audio/wav",
        headers={
            "X-Audio-Engine": engine,
            "X-Audio-Duration": str(duration),
            "Cache-Control": "public, max-age=86400",
        },
    )


@app.get("/api/audio/tts")
async def api_audio_tts_get(
    track: str = Query(..., pattern="^(en|zh)$"),
    text: str = Query(..., min_length=1, max_length=1500),
    speed: str = Query(default="1.0x", pattern="^(0\\.85x|1\\.0x)$"),
):
    wav_path, engine, duration = synthesize_speech_wav(track, text, speed)
    return FileResponse(
        path=str(wav_path),
        media_type="audio/wav",
        headers={
            "X-Audio-Engine": engine,
            "X-Audio-Duration": str(duration),
            "Cache-Control": "public, max-age=86400",
        },
    )


@app.post("/api/audio/stt")
async def api_audio_stt(
    track: str = Form(...),
    prompt_text: str = Form(default=""),
    audio: UploadFile = File(...),
):
    if track not in ("en", "zh"):
        raise HTTPException(status_code=400, detail="Track harus 'en' atau 'zh'.")

    audio_bytes = await audio.read()
    stt_info = transcribe_and_analyze_speaking(
        track=track,
        audio_bytes=audio_bytes,
        filename=audio.filename or "recording.wav",
    )

    transcript = stt_info["transcript"]
    with get_db() as conn:
        row = conn.execute(
            "SELECT elo_rating FROM skill_elo WHERE track = ? AND skill = 'speaking'",
            (track,),
        ).fetchone()
        spk_elo = float(row["elo_rating"]) if row else 1250.0

    if transcript:
        eval_res = await evaluate_writing_submission(
            track=track,
            prompt_text=f"[Latihan Lisan / Speaking] {prompt_text}",
            user_text=transcript,
            user_elo=spk_elo,
        )
        norm_score = float(eval_res.get("normalized_score", 0.75))
        with get_db() as conn:
            new_elo, delta = update_skill_elo(conn, track, "speaking", spk_elo, norm_score)
            log_study_activity(
                conn,
                track=track,
                activity_type="speaking",
                duration_minutes=5,
                accuracy=round(norm_score * 100.0, 1),
                elo_delta=delta,
                goal_key="output",
                details={"tempo": stt_info["tempo_value"], "pauses": stt_info["long_pauses"]},
            )
    else:
        eval_res = {
            "estimated_score_headline": "Belum ada suara jelas terdeteksi",
            "layman_fixes": [
                {
                    "title": "Tips Perekaman Mikrofon Lokal",
                    "explanation": (
                        "Pastikan izin mikrofon browser aktif dan berbicaralah dekat mikrofon selama 5-20 detik, "
                        "atau gunakan kotak latihan transkrip manual di bawah jika perangkat tanpa mikrofon."
                    ),
                }
            ],
            "model_revision": (
                "One study habit that really helps me is summarizing each chapter in my own words right after reading."
                if track == "en"
                else "我每天早上先听十分钟汉语录音，然后大声跟读三次。"
            ),
        }
        new_elo = spk_elo

    return {
        "stt": stt_info,
        "evaluation": eval_res,
        "new_speaking_elo": new_elo,
        "bootstrap": _build_bootstrap_payload(track_override=track),
    }


@app.post("/api/speaking/evaluate-text")
async def api_speaking_evaluate_text(req: SpeakingTextFallbackRequest):
    """Mode aksesibilitas & pengujian tanpa mikrofon fisik: nilai transkrip jawaban lisan."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT elo_rating FROM skill_elo WHERE track = ? AND skill = 'speaking'",
            (req.track,),
        ).fetchone()
        spk_elo = float(row["elo_rating"]) if row else 1250.0

    eval_res = await evaluate_writing_submission(
        track=req.track,
        prompt_text=f"[Latihan Lisan / Speaking] {req.prompt_text}",
        user_text=req.transcript_text,
        user_elo=spk_elo,
    )
    norm_score = float(eval_res.get("normalized_score", 0.76))
    with get_db() as conn:
        new_elo, delta = update_skill_elo(conn, req.track, "speaking", spk_elo, norm_score)
        log_study_activity(
            conn,
            track=req.track,
            activity_type="speaking",
            duration_minutes=4,
            accuracy=round(norm_score * 100.0, 1),
            elo_delta=delta,
            goal_key="output",
            details={"mode": "text_simulation"},
        )

    words = len(req.transcript_text.split()) if req.track == "en" else len(req.transcript_text.strip())
    return {
        "stt": {
            "engine": "manual-transcript-accessibility",
            "transcript": req.transcript_text.strip(),
            "duration_sec": 18.0,
            "tempo_value": 118 if req.track == "en" else 168,
            "tempo_unit": "kata/menit" if req.track == "en" else "karakter/menit",
            "tempo_status": "Stabil & Runtut",
            "long_pauses": 0,
            "units_count": words,
        },
        "evaluation": eval_res,
        "new_speaking_elo": new_elo,
        "bootstrap": _build_bootstrap_payload(track_override=req.track),
    }


@app.post("/api/exams/submit")
async def api_submit_exam(req: ExamSubmitRequest):
    en_exams = load_curriculum("en").get("mock_exams", {})
    zh_exams = load_curriculum("zh").get("mock_exams", {})
    all_exams = {**en_exams, **zh_exams}
    if req.exam_id not in all_exams:
        raise HTTPException(status_code=404, detail="Paket ujian tidak ditemukan.")

    exam_cfg = all_exams[req.exam_id]
    track = exam_cfg["track"]
    questions = exam_cfg["questions"]

    mcq_correct = 0
    mcq_total = 0
    writing_norm = 0.0
    writing_eval_summary: Optional[Dict[str, Any]] = None
    review_items: List[Dict[str, Any]] = []
    skill_outcomes: List[tuple] = []

    for idx, q in enumerate(questions):
        ans_val = req.answers.get(str(idx))
        if ans_val is None:
            ans_val = req.answers.get(q["q_id"])

        if q["type"] == "mcq":
            mcq_total += 1
            is_ok = isinstance(ans_val, int) and ans_val == int(q["correct"])
            if is_ok:
                mcq_correct += 1
            skill_outcomes.append((q["skill"], 1.0 if is_ok else 0.0, q.get("error_tag", "")))
            chosen_txt = (
                q["options"][ans_val]
                if (isinstance(ans_val, int) and 0 <= ans_val < len(q["options"]))
                else "Tidak dijawab"
            )
            review_items.append(
                {
                    "index": idx + 1,
                    "type": "mcq",
                    "header": q["header"],
                    "prompt": q["prompt"],
                    "is_correct": is_ok,
                    "status_label": "Benar" if is_ok else "Perlu Perbaikan",
                    "user_answer": chosen_txt,
                    "correct_answer": q["options"][int(q["correct"])],
                    "explanation": q["explain"],
                    "error_tag": q.get("error_tag", ""),
                }
            )
        else:
            essay_txt = str(ans_val or "").strip()
            min_len = 12 if track == "zh" else 25
            if len(essay_txt) >= min_len:
                writing_eval_summary = await evaluate_writing_submission(
                    track=track,
                    prompt_text=q["prompt"],
                    user_text=essay_txt,
                    user_elo=1380.0 if track == "en" else 1180.0,
                )
                writing_norm = float(writing_eval_summary.get("normalized_score", 0.72))
                status_lbl = f"Dinilai Rubrik ({writing_eval_summary['estimated_score_headline']})"
                fixes_joined = " ".join(
                    f"{fx['title']}: {fx['explanation']}"
                    for fx in writing_eval_summary.get("layman_fixes", [])[:2]
                )
                explain_txt = f"{fixes_joined} Contoh Revisi: {writing_eval_summary.get('model_revision', '')}"
                is_ok = writing_norm >= 0.65
            else:
                writing_norm = 0.2
                status_lbl = "Kosong / Terlalu Pendek"
                explain_txt = q["explain"]
                is_ok = False

            skill_outcomes.append(("writing", writing_norm, q.get("error_tag", "")))
            review_items.append(
                {
                    "index": idx + 1,
                    "type": "text",
                    "header": q["header"],
                    "prompt": q["prompt"],
                    "is_correct": is_ok,
                    "status_label": status_lbl,
                    "user_answer": essay_txt or "(Tidak diisi)",
                    "correct_answer": "Mengikuti 4 kriteria rubrik resmi",
                    "explanation": explain_txt,
                    "error_tag": q.get("error_tag", ""),
                }
            )

    mcq_ratio = mcq_correct / max(1, mcq_total)
    composite_ratio = round(mcq_ratio * 0.65 + writing_norm * 0.35, 3)

    if req.exam_id == "toefl":
        raw_band = 1.5 + composite_ratio * 4.5
        band_6 = max(1.0, min(6.0, round(raw_band * 2.0) / 2.0))
        b_map = load_curriculum("en")["rubrics"]["toefl_ibt_2026"]["band_to_120"]
        score_120 = b_map.get(f"{band_6:.1f}", int(round(composite_ratio * 116)))
        cefr_eq = "C1" if band_6 >= 5.0 else ("B2" if band_6 >= 4.0 else ("B1+" if band_6 >= 3.5 else "B1"))
        headline_score = f"Band {band_6:.1f} / 6.0"
        secondary_score = f"Konversi ~{score_120} / 120 • CEFR {cefr_eq}"
    elif req.exam_id == "ielts":
        raw_ielts = 3.5 + composite_ratio * 5.0
        band_9 = max(3.0, min(9.0, round(raw_ielts * 2.0) / 2.0))
        cefr_eq = "C1" if band_9 >= 7.0 else ("B2" if band_9 >= 6.0 else ("B1+" if band_9 >= 5.5 else "B1"))
        headline_score = f"Band {band_9:.1f} / 9.0"
        secondary_score = f"IELTS Academic • Setara CEFR {cefr_eq}"
    else:
        total_300 = int(round(90 + composite_ratio * 205))
        passed = total_300 >= 180
        cefr_eq = "HSK 3.0 Level 3"
        headline_score = f"{total_300} / 300 ({'LULUS' if passed else 'BELUM LULUS'})"
        secondary_score = "Ambang Lulus Resmi CLEC: 180 / 300"

    writing_lbl = (
        writing_eval_summary["estimated_score_headline"]
        if writing_eval_summary
        else "Belum memenuhi panjang minimum"
    )

    with get_db() as conn:
        for sk, sc, etag in skill_outcomes:
            target_item_elo = 1400.0 if track == "en" else 1200.0
            update_skill_elo(conn, track, sk, target_item_elo, sc)
            if etag:
                record_error_signal(conn, track, etag, is_mistake=(sc < 0.7))

        conn.execute(
            """
            INSERT INTO exam_attempts (
                exam_id, track, exam_title, headline_score, secondary_score,
                cefr_equivalent, mcq_correct, mcq_total, writing_score_label,
                duration_sec, answers_json, review_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                req.exam_id,
                track,
                exam_cfg["title"],
                headline_score,
                secondary_score,
                cefr_eq,
                mcq_correct,
                mcq_total,
                writing_lbl,
                req.duration_sec,
                json.dumps(req.answers, ensure_ascii=False),
                json.dumps(review_items, ensure_ascii=False),
                utc_now_iso(),
            ),
        )
        log_study_activity(
            conn,
            track=track,
            activity_type="exam",
            duration_minutes=max(2, int(round(req.duration_sec / 60.0))),
            accuracy=round(composite_ratio * 100.0, 1),
            elo_delta=0.0,
            goal_key="output",
            details={"exam_id": req.exam_id, "headline_score": headline_score},
        )

    return {
        "result": {
            "exam_id": req.exam_id,
            "exam_title": exam_cfg["title"],
            "headline_score": headline_score,
            "secondary_score": secondary_score,
            "cefr_equivalent": cefr_eq,
            "mcq_correct": mcq_correct,
            "mcq_total": mcq_total,
            "writing_score_label": writing_lbl,
            "duration_sec": req.duration_sec,
            "review_items": review_items,
        },
        "bootstrap": _build_bootstrap_payload(track_override=track),
    }
