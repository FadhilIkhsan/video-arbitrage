"""Core FFmpeg/FFprobe engine with Smart Remux, Auto-Fallback, and benchmark telemetry."""

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from video_arbitrage.benchmark import FileBenchmark, snapshot_rusage
from video_arbitrage.config import TARGET_PROFILES, TargetProfile


@dataclass(frozen=True)
class MediaProbe:
    video_codec: str | None
    audio_codec: str | None
    pix_fmt: str | None
    duration_sec: float


@dataclass(frozen=True)
class ConversionResult:
    source: Path
    output: Path
    mode: str  # "REMUX" | "RE-ENCODE" | "SKIPPED" | "FAILED"
    verified: bool
    message: str
    benchmark: FileBenchmark | None = None


def check_ffmpeg_installed() -> None:
    """Verify both ffmpeg and ffprobe are available on PATH."""
    for binary in ("ffmpeg", "ffprobe"):
        if shutil.which(binary) is None:
            msg = f"Binary '{binary}' tidak ditemukan. Install via: sudo apt install -y ffmpeg"
            raise RuntimeError(msg)


def probe_media(file_path: Path) -> MediaProbe:
    """Inspect video/audio codecs, pixel format, and duration using ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type,codec_name,pix_fmt:format=duration",
        "-of",
        "json",
        str(file_path),
    ]
    res = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if res.returncode != 0:
        msg = f"ffprobe gagal membaca {file_path.name}: {res.stderr.strip()}"
        raise RuntimeError(msg)

    payload = json.loads(res.stdout or "{}")
    video_codec: str | None = None
    audio_codec: str | None = None
    pix_fmt: str | None = None

    for stream in payload.get("streams", []):
        stype = stream.get("codec_type")
        if stype == "video" and video_codec is None:
            video_codec = stream.get("codec_name")
            pix_fmt = stream.get("pix_fmt")
        elif stype == "audio" and audio_codec is None:
            audio_codec = stream.get("codec_name")

    raw_dur = payload.get("format", {}).get("duration", 0.0)
    try:
        duration_sec = float(raw_dur)
    except (TypeError, ValueError):
        duration_sec = 0.0

    return MediaProbe(
        video_codec=video_codec,
        audio_codec=audio_codec,
        pix_fmt=pix_fmt,
        duration_sec=duration_sec,
    )


def can_smart_remux(probe: MediaProbe, profile: TargetProfile) -> bool:
    """Decide whether lossless remux is safe for preview & playback."""
    if probe.video_codec not in profile.remux_video_codecs:
        return False
    if probe.audio_codec is not None and probe.audio_codec not in profile.remux_audio_codecs:
        return False
    return not (probe.pix_fmt and probe.pix_fmt != "yuv420p")


def build_ffmpeg_command(
    src: Path,
    dst: Path,
    profile: TargetProfile,
    *,
    remux: bool,
    crf: int = 20,
) -> list[str]:
    """Build deterministic ffmpeg command for either Smart Remux or Re-Encode."""
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src)]

    if remux:
        cmd.extend(["-c", "copy"])
        if src.suffix.lower() == ".ts" and profile.extension == "mp4":
            cmd.extend(["-bsf:a", "aac_adtstoasc"])
    else:
        cmd.extend(
            [
                "-c:v",
                profile.fallback_video_codec,
                "-preset",
                "medium",
                "-crf",
                str(crf),
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                profile.fallback_audio_codec,
                "-b:a",
                "192k",
            ]
        )

    cmd.extend(profile.extra_output_args)
    cmd.append(str(dst))
    return cmd


def convert_file(
    src: Path,
    target_format: str,
    output_dir: Path,
    *,
    force: bool = False,
    force_reencode: bool = False,
    crf: int = 20,
) -> ConversionResult:
    """Convert a single media file into output_dir, verify integrity, and collect benchmark metrics."""
    profile = TARGET_PROFILES[target_format]
    output_dir.mkdir(parents=True, exist_ok=True)
    dst = output_dir / f"{src.stem}.{profile.extension}"

    if dst.exists() and not force:
        return ConversionResult(
            source=src,
            output=dst,
            mode="SKIPPED",
            verified=True,
            message="Output sudah ada (gunakan -f untuk menimpa).",
        )

    t0 = time.perf_counter()
    cpu0, _ = snapshot_rusage()
    input_bytes = src.stat().st_size if src.exists() else 0

    try:
        src_probe = probe_media(src)
    except RuntimeError as exc:
        return ConversionResult(
            source=src,
            output=dst,
            mode="FAILED",
            verified=False,
            message=str(exc),
        )

    use_remux = (not force_reencode) and can_smart_remux(src_probe, profile)
    mode_label = "REMUX" if use_remux else "RE-ENCODE"
    cmd = build_ffmpeg_command(src, dst, profile, remux=use_remux, crf=crf)

    res = subprocess.run(cmd, check=False, capture_output=True, text=True)

    if res.returncode != 0 and use_remux:
        mode_label = "RE-ENCODE"
        cmd = build_ffmpeg_command(src, dst, profile, remux=False, crf=crf)
        res = subprocess.run(cmd, check=False, capture_output=True, text=True)

    if res.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        dst.unlink(missing_ok=True)
        return ConversionResult(
            source=src,
            output=dst,
            mode="FAILED",
            verified=False,
            message=res.stderr.strip() or "Konversi gagal tanpa output valid.",
        )

    try:
        out_probe = probe_media(dst)
        is_valid = out_probe.video_codec is not None and out_probe.duration_sec > 0
    except RuntimeError:
        is_valid = False

    elapsed_sec = max(time.perf_counter() - t0, 1e-6)
    cpu1, _ = snapshot_rusage()
    cpu_time_sec = max(cpu1 - cpu0, 0.0)
    logical_cores = os.cpu_count() or 1
    cpu_single_core_pct = (cpu_time_sec / elapsed_sec) * 100.0
    cpu_all_cores_pct = min((cpu_time_sec / (elapsed_sec * logical_cores)) * 100.0, 100.0)

    if not is_valid:
        return ConversionResult(
            source=src,
            output=dst,
            mode="FAILED",
            verified=False,
            message="File hasil gagal verifikasi ffprobe (potensi crash saat preview).",
        )

    output_bytes = dst.stat().st_size
    speed_x = out_probe.duration_sec / elapsed_sec if out_probe.duration_sec > 0 else 0.0
    file_bench = FileBenchmark(
        elapsed_sec=elapsed_sec,
        cpu_time_sec=cpu_time_sec,
        cpu_single_core_pct=cpu_single_core_pct,
        cpu_all_cores_pct=cpu_all_cores_pct,
        input_bytes=input_bytes,
        output_bytes=output_bytes,
        media_duration_sec=out_probe.duration_sec,
        speed_x=speed_x,
    )

    return ConversionResult(
        source=src,
        output=dst,
        mode=mode_label,
        verified=True,
        message=(
            f"OK ({out_probe.video_codec}/{out_probe.audio_codec or 'no-audio'}, "
            f"{out_probe.duration_sec:.1f}s | {elapsed_sec:.2f}s, {speed_x:.1f}x, "
            f"ProcCPU {cpu_all_cores_pct:.1f}%)"
        ),
        benchmark=file_bench,
    )
