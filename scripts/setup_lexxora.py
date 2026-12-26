#!/usr/bin/env python3
"""
Lexxora Offline Setup & Asset Downloader
========================================
Menyiapkan seluruh direktori lokal, binary portable llama.cpp Windows CUDA (x64),
serta model Hugging Face (Qwen3-8B-GGUF / fallback Qwen3-4B-GGUF, faster-whisper-base CPU,
dan Piper TTS ONNX en_US + zh_CN) 100% terpusat di dalam folder proyek Lexxora.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = PROJECT_ROOT / "bin"
MODELS_DIR = PROJECT_ROOT / "models"
LLM_DIR = MODELS_DIR / "llm"
WHISPER_DIR = MODELS_DIR / "audio" / "whisper-base"
PIPER_DIR = MODELS_DIR / "audio" / "piper"
HF_CACHE_DIR = MODELS_DIR / ".hf_cache"
DATA_DIR = PROJECT_ROOT / "data"
AUDIO_CACHE_DIR = DATA_DIR / "audio_cache"

# Kunci seluruh cache Hugging Face di dalam Drive D (folder proyek Lexxora)
os.environ["HF_HOME"] = str(HF_CACHE_DIR)
os.environ["HUGGINGFACE_HUB_CACHE"] = str(HF_CACHE_DIR / "hub")
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

LLAMA_RELEASES_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=8"

LLM_SPECS = {
    "8b": {
        "repo_id": "Qwen/Qwen3-8B-GGUF",
        "filename": "Qwen3-8B-Q4_K_M.gguf",
        "min_bytes": 4_500_000_000,
        "label": "Qwen3-8B-Q4_K_M (Utama - 6 GB VRAM)",
    },
    "4b": {
        "repo_id": "Qwen/Qwen3-4B-GGUF",
        "filename": "Qwen3-4B-Q4_K_M.gguf",
        "min_bytes": 2_100_000_000,
        "label": "Qwen3-4B-Q4_K_M (Fallback Ringan)",
    },
}

PIPER_FILES = [
    (
        "en/en_US/lessac/medium/en_US-lessac-medium.onnx",
        "en_US-lessac-medium.onnx",
        40_000_000,
    ),
    (
        "en/en_US/lessac/medium/en_US-lessac-medium.onnx.json",
        "en_US-lessac-medium.onnx.json",
        1_000,
    ),
    (
        "zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx",
        "zh_CN-huayan-medium.onnx",
        40_000_000,
    ),
    (
        "zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx.json",
        "zh_CN-huayan-medium.onnx.json",
        1_000,
    ),
]

WHISPER_REPO = "Systran/faster-whisper-base"
WHISPER_REQUIRED_FILES = [
    "config.json",
    "model.bin",
    "tokenizer.json",
    "vocabulary.txt",
]


def banner(text: str) -> None:
    line = "=" * 72
    print(f"\n{line}\n  {text}\n{line}", flush=True)


def human_bytes(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0 or unit == "TB":
            return f"{num:.2f} {unit}"
        num /= 1024.0
    return f"{num:.2f} TB"


def ensure_directories() -> None:
    for folder in (
        BIN_DIR,
        LLM_DIR,
        WHISPER_DIR,
        PIPER_DIR,
        HF_CACHE_DIR,
        DATA_DIR,
        AUDIO_CACHE_DIR,
    ):
        folder.mkdir(parents=True, exist_ok=True)


def download_url_with_progress(
    url: str, dest: Path, expected_size: Optional[int] = None, max_attempts: int = 8
) -> Path:
    """Unduh file HTTP/HTTPS (HTTP/1.1) dengan auto-retry & resume parsial (.part)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest.with_suffix(dest.suffix + ".part")

    if dest.exists() and expected_size and dest.stat().st_size == expected_size:
        print(f"  [OK] File sudah lengkap: {dest.name} ({human_bytes(expected_size)})")
        return dest

    last_err: Optional[Exception] = None
    for attempt in range(1, max_attempts + 1):
        existing_bytes = part_path.stat().st_size if part_path.exists() else 0
        headers = {
            "User-Agent": "Lexxora-Setup/3.0",
            "Connection": "keep-alive",
        }
        if existing_bytes > 0:
            headers["Range"] = f"bytes={existing_bytes}-"

        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                status = getattr(resp, "status", 200)
                if status == 200 and existing_bytes > 0:
                    existing_bytes = 0
                mode = "ab" if (status == 206 and existing_bytes > 0) else "wb"
                content_len = resp.headers.get("Content-Length")
                total = (
                    existing_bytes + int(content_len)
                    if content_len is not None
                    else (expected_size or 0)
                )

                downloaded = existing_bytes
                start_t = time.time()
                last_print = 0.0
                chunk_size = 1024 * 512

                with open(part_path, mode) as fh:
                    while True:
                        chunk = resp.read(chunk_size)
                        if not chunk:
                            break
                        fh.write(chunk)
                        downloaded += len(chunk)
                        now = time.time()
                        if now - last_print >= 0.35:
                            elapsed = max(0.001, now - start_t)
                            speed = (downloaded - existing_bytes) / elapsed
                            if total > 0:
                                pct = min(100.0, downloaded * 100.0 / total)
                                bar_fill = int(pct // 4)
                                bar = "#" * bar_fill + "-" * (25 - bar_fill)
                                msg = (
                                    f"\r  [{bar}] {pct:5.1f}% | "
                                    f"{human_bytes(downloaded)} / {human_bytes(total)} | "
                                    f"{human_bytes(speed)}/s"
                                )
                            else:
                                msg = f"\r  Mengunduh {human_bytes(downloaded)} ({human_bytes(speed)}/s)"
                            sys.stdout.write(msg)
                            sys.stdout.flush()
                            last_print = now
                sys.stdout.write("\n")
                sys.stdout.flush()

                if total > 0 and part_path.stat().st_size < total:
                    raise IOError(
                        f"Stream terputus pada {human_bytes(part_path.stat().st_size)} / {human_bytes(total)}"
                    )
                last_err = None
                break
        except urllib.error.HTTPError as exc:
            if exc.code == 416 and part_path.exists():
                last_err = None
                break
            last_err = exc
            print(f"\n  [RETRY {attempt}/{max_attempts}] HTTP {exc.code}, melanjutkan dalam 2 detik ...")
            time.sleep(2.0)
        except Exception as exc:
            last_err = exc
            cur_sz = part_path.stat().st_size if part_path.exists() else 0
            print(
                f"\n  [RETRY {attempt}/{max_attempts}] Koneksi di-reset pada {human_bytes(cur_sz)} ({exc}), resume dalam 2 detik ..."
            )
            time.sleep(2.0)

    if last_err is not None:
        raise RuntimeError(f"Gagal mengunduh {dest.name} setelah {max_attempts} percobaan: {last_err}")

    if expected_size and part_path.stat().st_size < expected_size:
        raise RuntimeError(
            f"Ukuran unduhan tidak lengkap untuk {dest.name}: "
            f"{part_path.stat().st_size} < {expected_size}"
        )

    part_path.replace(dest)
    return dest


def check_llama_binaries() -> Tuple[bool, List[str]]:
    llama_server = BIN_DIR / "llama-server.exe"
    cudart_dlls = list(BIN_DIR.glob("cudart64_*.dll"))
    cublas_dlls = list(BIN_DIR.glob("cublas64_*.dll"))
    missing: List[str] = []
    if not llama_server.exists():
        missing.append("llama-server.exe")
    if not cudart_dlls:
        missing.append("cudart64_*.dll")
    if not cublas_dlls:
        missing.append("cublas64_*.dll")
    return (len(missing) == 0), missing


def find_latest_llama_cuda_assets() -> Tuple[str, Dict, Optional[Dict]]:
    req = urllib.request.Request(
        LLAMA_RELEASES_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Lexxora-Setup/3.0",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        releases = json.loads(resp.read().decode("utf-8"))

    # Prioritaskan CUDA 12.4 x64 sesuai spesifikasi GTX 1660 Ti (Driver 610.88)
    preferred_tags = ("win-cuda-12.4-x64.zip", "win-cuda-12.", "win-cuda-")
    for pref in preferred_tags:
        for rel in releases:
            tag = rel.get("tag_name", "unknown")
            assets = rel.get("assets", [])
            llama_asset = None
            cudart_asset = None
            for asset in assets:
                name = asset.get("name", "")
                if not name.endswith(".zip") or "x64" not in name:
                    continue
                if name.startswith("llama-") and pref in name:
                    llama_asset = asset
                elif name.startswith("cudart-llama-") and pref in name:
                    cudart_asset = asset
            if llama_asset and cudart_asset:
                return tag, llama_asset, cudart_asset
            if llama_asset and not cudart_asset:
                # Cari cudart dari rilis lain yang cocok versi CUDA-nya
                for rel2 in releases:
                    for a2 in rel2.get("assets", []):
                        n2 = a2.get("name", "")
                        if n2.startswith("cudart-llama-") and "win-cuda-12" in n2 and n2.endswith("x64.zip"):
                            return tag, llama_asset, a2
                return tag, llama_asset, None

    raise RuntimeError("Tidak menemukan aset Windows CUDA x64 pada rilis GitHub llama.cpp.")


def extract_zip_flat_or_preserve(zip_path: Path, target_dir: Path) -> None:
    print(f"  Mengekstrak {zip_path.name} -> {target_dir} ...", flush=True)
    with zipfile.ZipFile(zip_path, "r") as zf:
        members = zf.infolist()
        # Cek apakah seluruh file berada di dalam 1 subfolder root (mis. build/bin/...)
        file_members = [m for m in members if not m.is_dir()]
        server_member = next(
            (m for m in file_members if Path(m.filename).name.lower() == "llama-server.exe"),
            None,
        )
        prefix = ""
        if server_member:
            parent_posix = Path(server_member.filename).parent.as_posix()
            if parent_posix != ".":
                prefix = parent_posix.rstrip("/") + "/"

        for member in file_members:
            rel_name = member.filename
            if prefix and rel_name.startswith(prefix):
                rel_name = rel_name[len(prefix):]
            elif not prefix and "/" in rel_name:
                # Untuk paket cudart yang menaruh DLL di subfolder
                if rel_name.lower().endswith((".dll", ".exe")):
                    rel_name = Path(rel_name).name
            if not rel_name:
                continue
            out_path = target_dir / rel_name
            out_path.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, open(out_path, "wb") as dst:
                shutil.copyfileobj(src, dst)


def setup_llama_cuda(force: bool = False) -> None:
    banner("1/4 Runtime Portable llama.cpp Windows CUDA (bin\\)")
    ok, missing = check_llama_binaries()
    if ok and not force:
        print(f"  [OK] llama-server.exe + CUDA Runtime DLL sudah siap di {BIN_DIR}")
        return

    print(f"  Mencari rilis resmi ggml-org/llama.cpp Windows CUDA x64 ...")
    tag, llama_asset, cudart_asset = find_latest_llama_cuda_assets()
    print(f"  Rilis ditemukan: {tag}")
    downloads_cache = BIN_DIR / "_downloads"
    downloads_cache.mkdir(parents=True, exist_ok=True)

    for asset in (llama_asset, cudart_asset):
        if not asset:
            continue
        name = asset["name"]
        url = asset["browser_download_url"]
        size = int(asset.get("size") or 0)
        print(f"\n  -> Mengunduh {name} ({human_bytes(size)})")
        zip_dest = downloads_cache / name
        download_url_with_progress(url, zip_dest, expected_size=size)
        extract_zip_flat_or_preserve(zip_dest, BIN_DIR)

    ok_after, missing_after = check_llama_binaries()
    if not ok_after:
        raise RuntimeError(
            f"Ekstraksi llama.cpp selesai tetapi file berikut belum ditemukan di {BIN_DIR}: {missing_after}"
        )

    # Bersihkan arsip zip sementara agar hemat ruang disk
    shutil.rmtree(downloads_cache, ignore_errors=True)
    print(f"  [SUKSES] Runtime portable llama-server CUDA siap di {BIN_DIR}")


def setup_piper_voices(force: bool = False) -> None:
    banner("2/4 Offline CPU Text-to-Speech: Piper ONNX Voices (EN + ZH)")
    from huggingface_hub import hf_hub_download

    for hf_path, local_name, min_size in PIPER_FILES:
        target = PIPER_DIR / local_name
        if target.exists() and target.stat().st_size >= min_size and not force:
            print(f"  [OK] {local_name} sudah tersedia ({human_bytes(target.stat().st_size)})")
            continue

        print(f"  -> Mengunduh rhasspy/piper-voices :: {hf_path}")
        try:
            cached_file = hf_hub_download(
                repo_id="rhasspy/piper-voices",
                filename=hf_path,
                cache_dir=str(HF_CACHE_DIR / "hub"),
            )
            shutil.copy2(cached_file, target)
        except Exception as exc:
            print(f"  [FALLBACK] Koneksi HF Hub di-reset ({exc}); mencoba jalur HTTPS langsung ...")
            direct_url = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/{hf_path}"
            download_url_with_progress(direct_url, target)

        if target.stat().st_size < min_size:
            raise RuntimeError(f"Ukuran file Piper tidak valid: {target}")
        print(f"  [OK] Tersimpan: {target} ({human_bytes(target.stat().st_size)})")


def setup_faster_whisper(force: bool = False) -> None:
    banner("3/4 Offline CPU Speech-to-Text: Systran/faster-whisper-base (int8)")
    from huggingface_hub import snapshot_download

    ready = all((WHISPER_DIR / f).exists() for f in WHISPER_REQUIRED_FILES)
    if ready and not force:
        model_bin = WHISPER_DIR / "model.bin"
        print(
            f"  [OK] faster-whisper-base sudah tersedia di {WHISPER_DIR} "
            f"({human_bytes(model_bin.stat().st_size)})"
        )
        return

    print(f"  -> Mengunduh {WHISPER_REPO} ke {WHISPER_DIR} ...")
    try:
        snapshot_download(
            repo_id=WHISPER_REPO,
            local_dir=str(WHISPER_DIR),
            cache_dir=str(HF_CACHE_DIR / "hub"),
        )
    except Exception as exc:
        print(f"  [FALLBACK] Beralih ke unduhan file individual HTTPS untuk {WHISPER_REPO} ({exc}) ...")
        for fname in WHISPER_REQUIRED_FILES:
            dest = WHISPER_DIR / fname
            if not dest.exists() or dest.stat().st_size == 0:
                url = f"https://huggingface.co/{WHISPER_REPO}/resolve/main/{fname}"
                print(f"     Mengunduh {fname} ...")
                download_url_with_progress(url, dest)

    missing = [f for f in WHISPER_REQUIRED_FILES if not (WHISPER_DIR / f).exists()]
    if missing:
        raise RuntimeError(f"File faster-whisper belum lengkap: {missing}")
    print(f"  [SUKSES] faster-whisper-base siap digunakan di CPU (0 MB beban VRAM).")


def verify_gguf_header(path: Path, min_bytes: int) -> bool:
    if not path.exists() or path.stat().st_size < min_bytes:
        return False
    with open(path, "rb") as fh:
        magic = fh.read(4)
    return magic == b"GGUF"


def setup_qwen_llm(variant: str = "8b", force: bool = False) -> None:
    banner("4/4 Offline GPU LLM: Qwen3 GGUF (Constrained JSON + Zero-Jargon)")

    variants = ["8b", "4b"] if variant == "both" else [variant]
    for key in variants:
        spec = LLM_SPECS[key]
        target = LLM_DIR / spec["filename"]
        if verify_gguf_header(target, spec["min_bytes"]) and not force:
            print(
                f"  [OK] {spec['filename']} terverifikasi GGUF valid "
                f"({human_bytes(target.stat().st_size)})"
            )
            continue

        print(f"  -> Mengunduh {spec['repo_id']} :: {spec['filename']}")
        print(f"     Tujuan: {LLM_DIR} (Mendukung HTTP/1.1 Range Resume otomatis)")
        direct_url = f"https://huggingface.co/{spec['repo_id']}/resolve/main/{spec['filename']}"
        final_path = download_url_with_progress(direct_url, target, max_attempts=15)

        if not verify_gguf_header(final_path, spec["min_bytes"]):
            raise RuntimeError(
                f"Validasi magic header GGUF gagal atau ukuran kurang untuk {final_path}"
            )
        print(
            f"  [SUKSES] {spec['filename']} siap dijalankan di GPU GTX 1660 Ti "
            f"({human_bytes(final_path.stat().st_size)})"
        )


def print_verification_report() -> int:
    banner("Laporan Verifikasi Integritas Aset Offline Lexxora")
    ok_llama, missing_llama = check_llama_binaries()
    ok_whisper = all((WHISPER_DIR / f).exists() for f in WHISPER_REQUIRED_FILES)
    ok_piper = all(
        (PIPER_DIR / local_name).exists() and (PIPER_DIR / local_name).stat().st_size >= min_sz
        for _, local_name, min_sz in PIPER_FILES
    )
    gguf_8b = LLM_DIR / LLM_SPECS["8b"]["filename"]
    gguf_4b = LLM_DIR / LLM_SPECS["4b"]["filename"]
    ok_8b = verify_gguf_header(gguf_8b, LLM_SPECS["8b"]["min_bytes"])
    ok_4b = verify_gguf_header(gguf_4b, LLM_SPECS["4b"]["min_bytes"])

    rows = [
        (
            "llama.cpp Windows CUDA Runtime",
            ok_llama,
            str(BIN_DIR / "llama-server.exe") if ok_llama else f"Kurang: {', '.join(missing_llama)}",
        ),
        (
            "Piper TTS Voices (en_US + zh_CN)",
            ok_piper,
            str(PIPER_DIR),
        ),
        (
            "Faster-Whisper Base (CPU int8)",
            ok_whisper,
            str(WHISPER_DIR),
        ),
        (
            "Qwen3-8B-Q4_K_M.gguf (Utama)",
            ok_8b,
            f"{human_bytes(gguf_8b.stat().st_size)}" if ok_8b else "Belum terunduh",
        ),
        (
            "Qwen3-4B-Q4_K_M.gguf (Cadangan)",
            ok_4b,
            f"{human_bytes(gguf_4b.stat().st_size)}" if ok_4b else "Opsional (belum diunduh)",
        ),
    ]

    for title, status, detail in rows:
        badge = "[READY]" if status else "[MISSING]"
        print(f"  {badge:<10} {title:<35} -> {detail}")

    core_ready = ok_llama and ok_piper and ok_whisper and (ok_8b or ok_4b)
    print("-" * 72)
    if core_ready:
        print("  STATUS AKHIR: 100% SIAP OFFLINE. Jalankan Mulai_Lexxora.bat.")
        return 0
    print("  STATUS AKHIR: Sebagian komponen model masih perlu diunduh.")
    return 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Setup & Pengunduh Otomatis Model Offline Lexxora")
    parser.add_argument(
        "--model",
        choices=["8b", "4b", "both"],
        default="8b",
        help="Varian model Qwen3 GGUF yang diunduh (default: 8b untuk GTX 1660 Ti 6 GB)",
    )
    parser.add_argument("--skip-llama", action="store_true", help="Lewati unduhan binary llama.cpp CUDA")
    parser.add_argument("--skip-audio", action="store_true", help="Lewati unduhan model Piper TTS & Faster-Whisper")
    parser.add_argument("--skip-llm", action="store_true", help="Lewati unduhan model GGUF LLM")
    parser.add_argument("--verify-only", action="store_true", help="Hanya periksa kelengkapan file lokal tanpa mengunduh")
    parser.add_argument("--force", action="store_true", help="Unduh ulang file meskipun sudah ada")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    ensure_directories()

    if args.verify_only:
        return print_verification_report()

    try:
        if not args.skip_llama:
            setup_llama_cuda(force=args.force)
        if not args.skip_audio:
            setup_piper_voices(force=args.force)
            setup_faster_whisper(force=args.force)
        if not args.skip_llm:
            setup_qwen_llm(variant=args.model, force=args.force)
    except KeyboardInterrupt:
        print("\n[DIBATALKAN] Unduhan dihentikan pengguna. Jalankan ulang skrip untuk resume otomatis.")
        return 130
    except Exception as exc:
        print(f"\n[ERROR] Setup menemui kendala: {exc}", file=sys.stderr)
        return 1

    return print_verification_report()


if __name__ == "__main__":
    raise SystemExit(main())
