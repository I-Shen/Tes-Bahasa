"""
Pipeline Audio Offline 100% CPU (0 MB Beban GPU VRAM)
=====================================================
- Offline TTS : Piper ONNX (en_US-lessac-medium & zh_CN-huayan-medium) di CPU.
- Offline STT : faster-whisper (Systran/faster-whisper-base, kuantisasi int8) di CPU.
- Dilengkapi graceful fallback WAV murni & analisis tempo bicara agar sistem
  tetap responsif meskipun model audio sedang dalam proses unduhan awal.
"""

from __future__ import annotations

import hashlib
import io
import math
import struct
import tempfile
import threading
import wave
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import numpy as np

from app.config import AUDIO_CACHE_DIR, PIPER_VOICE_MODELS, WHISPER_DIR, ensure_runtime_dirs

_PIPER_LOCK = threading.Lock()
_WHISPER_LOCK = threading.Lock()
_LOADED_PIPER_VOICES: Dict[str, Any] = {}
_WHISPER_MODEL: Any = None


def check_audio_models_status() -> Dict[str, Any]:
    en_onnx = PIPER_VOICE_MODELS["en"]
    zh_onnx = PIPER_VOICE_MODELS["zh"]
    piper_en_ok = en_onnx.exists() and en_onnx.with_suffix(".onnx.json").exists()
    piper_zh_ok = zh_onnx.exists() and zh_onnx.with_suffix(".onnx.json").exists()
    whisper_ok = (WHISPER_DIR / "model.bin").exists() and (WHISPER_DIR / "config.json").exists()

    return {
        "piper_en_ready": piper_en_ok,
        "piper_zh_ready": piper_zh_ok,
        "piper_ready": piper_en_ok and piper_zh_ok,
        "whisper_ready": whisper_ok,
        "device": "CPU (0 MB VRAM)",
        "whisper_compute_type": "int8",
    }


def _get_piper_voice(track: str) -> Optional[Any]:
    lang = "zh" if track == "zh" else "en"
    onnx_path = PIPER_VOICE_MODELS[lang]
    cfg_path = Path(str(onnx_path) + ".json")
    if not onnx_path.exists() or not cfg_path.exists():
        return None

    with _PIPER_LOCK:
        if lang in _LOADED_PIPER_VOICES:
            return _LOADED_PIPER_VOICES[lang]
        try:
            from piper_tts import PiperVoice
        except ImportError:
            from piper.voice import PiperVoice  # type: ignore

        voice = PiperVoice.load(
            model_path=str(onnx_path),
            config_path=str(cfg_path),
            use_cuda=False,  # KUNCI KETAT: 0 MB beban GPU VRAM
        )
        _LOADED_PIPER_VOICES[lang] = voice
        return voice


def _generate_fallback_tone_wav(dest: Path, duration_sec: float = 1.6) -> Path:
    """Hasilkan file WAV lembut bebas error jika model ONNX Piper belum selesai diunduh."""
    sample_rate = 22050
    total_frames = int(sample_rate * duration_sec)
    buf = bytearray()
    for i in range(total_frames):
        t = i / sample_rate
        freq = 440.0 if t < (duration_sec * 0.5) else 554.37
        env = min(1.0, i / 1200.0) * math.exp(-2.2 * (t % (duration_sec * 0.5)))
        sample = int(max(-32767, min(32767, 9500.0 * env * math.sin(2.0 * math.pi * freq * t))))
        buf.extend(struct.pack("<h", sample))

    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))
    return dest


def synthesize_speech_wav(track: str, text: str, speed: str = "1.0x") -> Tuple[Path, str, float]:
    """
    Sintesis teks menjadi file WAV lokal ter-cache di data/audio_cache/.
    Mengembalikan (wav_path, engine_name, duration_seconds).
    """
    ensure_runtime_dirs()
    clean_text = (text or "").strip()
    if not clean_text:
        clean_text = "Lexxora offline audio ready."

    length_scale = 1.18 if speed == "0.85x" else 1.0
    cache_key = hashlib.sha256(f"{track}|{speed}|{clean_text}".encode("utf-8")).hexdigest()[:24]

    voice = _get_piper_voice(track)
    if voice is not None:
        out_path = AUDIO_CACHE_DIR / f"piper_{track}_{cache_key}.wav"
        if not out_path.exists() or out_path.stat().st_size < 200:
            try:
                from piper_tts import SynthesisConfig
            except ImportError:
                SynthesisConfig = None  # type: ignore

            with _PIPER_LOCK:
                with wave.open(str(out_path), "wb") as wf:
                    if SynthesisConfig is not None and hasattr(voice, "synthesize_wav"):
                        syn_cfg = SynthesisConfig(length_scale=length_scale)
                        voice.synthesize_wav(clean_text, wf, syn_config=syn_cfg)
                    elif hasattr(voice, "synthesize_wav"):
                        voice.synthesize_wav(clean_text, wf)
                    else:
                        voice.synthesize(clean_text, wf)
        dur = _read_wav_duration(out_path)
        return out_path, "piper-onnx-cpu", dur

    fallback_path = AUDIO_CACHE_DIR / f"fallback_{track}_{cache_key}.wav"
    if not fallback_path.exists():
        _generate_fallback_tone_wav(fallback_path, duration_sec=1.5)
    return fallback_path, "acoustic-fallback-cpu", _read_wav_duration(fallback_path)


def _read_wav_duration(wav_path: Path) -> float:
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.getnframes()
            rate = max(1, wf.getframerate())
            return round(frames / float(rate), 2)
    except Exception:
        return 1.5


def _get_whisper_model() -> Optional[Any]:
    if not (WHISPER_DIR / "model.bin").exists():
        return None
    global _WHISPER_MODEL
    with _WHISPER_LOCK:
        if _WHISPER_MODEL is not None:
            return _WHISPER_MODEL
        from faster_whisper import WhisperModel

        _WHISPER_MODEL = WhisperModel(
            str(WHISPER_DIR),
            device="cpu",
            compute_type="int8",
            cpu_threads=4,
            local_files_only=True,
        )
        return _WHISPER_MODEL


def _decode_pcm16_wav_to_float32_16k(audio_bytes: bytes) -> Optional[Tuple[np.ndarray, float]]:
    """Decode WAV PCM 16-bit langsung di memori tanpa membutuhkan ffmpeg eksternal."""
    if len(audio_bytes) < 44 or audio_bytes[:4] != b"RIFF":
        return None
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            src_rate = wf.getframerate()
            n_frames = wf.getnframes()
            if sampwidth != 2 or n_frames == 0:
                return None
            raw = wf.readframes(n_frames)

        pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if channels > 1:
            pcm = pcm.reshape(-1, channels).mean(axis=1)

        duration = len(pcm) / float(src_rate)
        if src_rate != 16000 and len(pcm) > 1:
            target_len = int(round(duration * 16000))
            x_old = np.linspace(0.0, 1.0, num=len(pcm), endpoint=False)
            x_new = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
            pcm = np.interp(x_new, x_old, pcm).astype(np.float32)

        return pcm, round(duration, 2)
    except Exception:
        return None


def transcribe_and_analyze_speaking(
    track: str,
    audio_bytes: bytes,
    filename: str = "recording.wav",
) -> Dict[str, Any]:
    """
    Transkripsi rekaman mikrofon dengan faster-whisper CPU int8 + hitung tempo & jeda bicara.
    """
    lang = "zh" if track == "zh" else "en"
    model = _get_whisper_model()

    decoded_wav = _decode_pcm16_wav_to_float32_16k(audio_bytes)
    duration_sec = decoded_wav[1] if decoded_wav else 0.0

    if model is None:
        return {
            "engine": "whisper-pending",
            "transcript": "",
            "duration_sec": round(duration_sec, 2),
            "tempo_value": 0,
            "tempo_unit": "karakter/menit" if lang == "zh" else "kata/menit",
            "tempo_status": "Model Whisper belum terunduh",
            "long_pauses": 0,
        }

    segments_list = []
    with _WHISPER_LOCK:
        if decoded_wav is not None:
            audio_np, duration_sec = decoded_wav
            segments, info = model.transcribe(
                audio_np,
                language=lang,
                beam_size=3,
                vad_filter=True,
                condition_on_previous_text=False,
            )
            segments_list = list(segments)
        else:
            suffix = Path(filename).suffix or ".webm"
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(audio_bytes)
                tmp_path = Path(tmp.name)
            try:
                segments, info = model.transcribe(
                    str(tmp_path),
                    language=lang,
                    beam_size=3,
                    vad_filter=True,
                    condition_on_previous_text=False,
                )
                segments_list = list(segments)
                duration_sec = round(float(getattr(info, "duration", 0.0) or 0.0), 2)
            finally:
                tmp_path.unlink(missing_ok=True)

    transcript = " ".join(seg.text.strip() for seg in segments_list if seg.text.strip()).strip()
    if lang == "zh":
        transcript = transcript.replace(" ", "")

    long_pauses = 0
    prev_end = None
    for seg in segments_list:
        if prev_end is not None and (seg.start - prev_end) > 0.75:
            long_pauses += 1
        prev_end = seg.end

    eff_dur = max(1.5, duration_sec or (prev_end or 4.0))
    if lang == "en":
        units = len([w for w in transcript.split() if w])
        tempo = int(round((units / eff_dur) * 60.0)) if units > 0 else 0
        unit_lbl = "kata/menit"
        if tempo == 0:
            t_status = "Suara tidak terdengar"
        elif 95 <= tempo <= 155:
            t_status = "Stabil & Jelas"
        elif tempo < 95:
            t_status = "Agak Pelan (Perkuat Kelancaran)"
        else:
            t_status = "Cukup Cepat (Jaga Artikulasi)"
    else:
        units = len([c for c in transcript if "\u4e00" <= c <= "\u9fff"])
        tempo = int(round((units / eff_dur) * 60.0)) if units > 0 else 0
        unit_lbl = "karakter/menit"
        if tempo == 0:
            t_status = "Suara tidak terdengar"
        elif 130 <= tempo <= 230:
            t_status = "Stabil & Nada Terkontrol"
        elif tempo < 130:
            t_status = "Agak Pelan (Latih Kelancaran)"
        else:
            t_status = "Cepat"

    return {
        "engine": "faster-whisper-cpu-int8",
        "transcript": transcript,
        "duration_sec": round(eff_dur, 1),
        "tempo_value": tempo,
        "tempo_unit": unit_lbl,
        "tempo_status": t_status,
        "long_pauses": long_pauses,
    }
