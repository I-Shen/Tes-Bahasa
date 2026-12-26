"""Konfigurasi terpusat Lexxora v3.0 (100% terisolasi di dalam folder proyek)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
APP_DIR = PROJECT_ROOT / "app"
STATIC_DIR = PROJECT_ROOT / "static"
CURRICULUM_DIR = PROJECT_ROOT / "curriculum"
DATA_DIR = PROJECT_ROOT / "data"
AUDIO_CACHE_DIR = DATA_DIR / "audio_cache"
DB_PATH = DATA_DIR / "lexxora.db"

BIN_DIR = PROJECT_ROOT / "bin"
LLAMA_SERVER_EXE = BIN_DIR / "llama-server.exe"

MODELS_DIR = PROJECT_ROOT / "models"
LLM_DIR = MODELS_DIR / "llm"
WHISPER_DIR = MODELS_DIR / "audio" / "whisper-base"
PIPER_DIR = MODELS_DIR / "audio" / "piper"
HF_CACHE_DIR = MODELS_DIR / ".hf_cache"

# Pastikan cache Hugging Face tidak pernah bocor ke Drive C
os.environ.setdefault("HF_HOME", str(HF_CACHE_DIR))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(HF_CACHE_DIR / "hub"))
os.environ.setdefault("HF_HUB_OFFLINE", "1")

# Konfigurasi Runtime Server
APP_HOST = os.environ.get("LEXXORA_HOST", "127.0.0.1")
APP_PORT = int(os.environ.get("LEXXORA_PORT", "8000"))

LLAMA_HOST = os.environ.get("LEXXORA_LLAMA_HOST", "127.0.0.1")
LLAMA_PORT = int(os.environ.get("LEXXORA_LLAMA_PORT", "8081"))
LLAMA_BASE_URL = f"http://{LLAMA_HOST}:{LLAMA_PORT}"
LLAMA_CTX_SIZE = 4096
LLAMA_GPU_LAYERS = 99

PRIMARY_GGUF_Candidates = [
    "Qwen3-8B-Q4_K_M.gguf",
    "Qwen2.5-7B-Instruct-Q4_K_M.gguf",
    "Qwen3-4B-Q4_K_M.gguf",
]

PIPER_VOICE_MODELS = {
    "en": PIPER_DIR / "en_US-lessac-medium.onnx",
    "zh": PIPER_DIR / "zh_CN-huayan-medium.onnx",
}


def ensure_runtime_dirs() -> None:
    for d in (DATA_DIR, AUDIO_CACHE_DIR, LLM_DIR, WHISPER_DIR, PIPER_DIR):
        d.mkdir(parents=True, exist_ok=True)


def resolve_active_gguf() -> Optional[Path]:
    """Pilih file GGUF terbaik yang sudah terunduh valid di models/llm/."""
    for name in PRIMARY_GGUF_Candidates:
        p = LLM_DIR / name
        if p.exists() and p.stat().st_size > 500_000_000:
            return p
    if LLM_DIR.exists():
        for p in sorted(LLM_DIR.glob("*.gguf")):
            if p.stat().st_size > 500_000_000:
                return p
    return None
