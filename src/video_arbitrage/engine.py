"""Core FFmpeg/FFprobe engine with Smart Remux, Auto-Fallback, Size-Based Splitting, and Telemetry."""

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from video_arbitrage.benchmark import FileBenchmark, snapshot_rusage
from video_arbitrage.config import TARGET_PROFILES, TargetProfile, format_bytes_human


@dataclass(frozen=True)
class MediaProbe:
    video_codec: str | None
    audio_codec: str | None
    pix_fmt: str | None
    duration_sec: float


@dataclass(frozen=True)
class SplitPartInfo:
    path: Path
    part_number: int
    size_bytes: int
    duration_sec: float


@dataclass(frozen=True)
class ConversionResult:
    source: Path
    output: Path
    mode: str  # "REMUX" | "RE-ENCODE" | "SPLIT" | "SKIPPED" | "FAILED"
    verified: bool
    message: str
    benchmark: FileBenchmark | None = None
    parts: tuple[SplitPartInfo, ...] = ()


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


def split_video_by_size(
    src: Path,
    output_dir: Path,
    max_bytes: int,
    *,
    force: bool = False,
    stem_override: str | None = None,
) -> ConversionResult:
    """Split a video file losslessly (-c copy) into playable parts each <= max_bytes."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = stem_override or src.stem
    ext = src.suffix.lower().lstrip(".") or "mp4"

    if not src.exists() or not src.is_file():
        return ConversionResult(
            source=src,
            output=output_dir / f"{stem}_part01.{ext}",
            mode="FAILED",
            verified=False,
            message=f"File tidak ditemukan: {src}",
        )

    src_size = src.stat().st_size
    first_part_preview = output_dir / f"{stem}_part01.{ext}"

    if src_size <= max_bytes:
        return ConversionResult(
            source=src,
            output=src,
            mode="SKIPPED",
            verified=True,
            message=(
                f"Ukuran {format_bytes_human(src_size)} sudah <= batas "
                f"{format_bytes_human(max_bytes)} (tidak perlu dipotong)."
            ),
        )

    if first_part_preview.exists() and not force:
        return ConversionResult(
            source=src,
            output=first_part_preview,
            mode="SKIPPED",
            verified=True,
            message=f"{first_part_preview.name} sudah ada (gunakan -f untuk menimpa).",
        )

    t0 = time.perf_counter()
    cpu0, _ = snapshot_rusage()

    try:
        src_probe = probe_media(src)
    except RuntimeError as exc:
        return ConversionResult(
            source=src,
            output=first_part_preview,
            mode="FAILED",
            verified=False,
            message=str(exc),
        )

    if src_probe.duration_sec <= 0 or src_probe.video_codec is None:
        return ConversionResult(
            source=src,
            output=first_part_preview,
            mode="FAILED",
            verified=False,
            message="Stream video tidak valid atau durasi 0 detik.",
        )

    # Hapus sisa part lama dengan prefix sama jika -f digunakan
    if force:
        for old_part in output_dir.glob(f"{stem}_part*.{ext}"):
            old_part.unlink(missing_ok=True)

    avg_bytes_per_sec = src_size / src_probe.duration_sec
    # Margin 0.95 menjaga agar lonjakan bitrate VBR tidak melebihi max_bytes
    target_chunk_dur = max((max_bytes * 0.95) / avg_bytes_per_sec, 1.0)

    parts: list[SplitPartInfo] = []
    start_sec = 0.0
    part_num = 0
    total_written_bytes = 0

    while start_sec < (src_probe.duration_sec - 0.25) and part_num < 500:
        part_num += 1
        part_path = output_dir / f"{stem}_part{part_num:02d}.{ext}"
        remaining_dur = src_probe.duration_sec - start_sec
        cur_dur = min(target_chunk_dur, remaining_dur)

        # Adaptive overshoot guard (maksimal 3 percobaan jika adegan VBR melampaui max_bytes)
        for _attempt in range(3):
            cmd = [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{start_sec:.3f}",
                "-i",
                str(src),
                "-t",
                f"{cur_dur:.3f}",
                "-c",
                "copy",
                "-avoid_negative_ts",
                "make_zero",
            ]
            if ext in ("mp4", "mov"):
                cmd.extend(["-movflags", "+faststart"])
            cmd.append(str(part_path))

            res = subprocess.run(cmd, check=False, capture_output=True, text=True)
            if res.returncode != 0 or not part_path.exists() or part_path.stat().st_size == 0:
                part_path.unlink(missing_ok=True)
                return ConversionResult(
                    source=src,
                    output=part_path,
                    mode="FAILED",
                    verified=False,
                    message=res.stderr.strip() or f"Gagal memotong part {part_num:02d}.",
                )

            part_size = part_path.stat().st_size
            if part_size <= max_bytes or cur_dur <= 1.0:
                break
            # Pangkas durasi secara proporsional terhadap kelebihan ukuran
            ratio = (max_bytes / part_size) * 0.94
            cur_dur = max(1.0, cur_dur * ratio)

        try:
            part_probe = probe_media(part_path)
            part_dur = part_probe.duration_sec
            valid_part = part_probe.video_codec is not None and part_dur > 0
        except RuntimeError:
            valid_part = False
            part_dur = 0.0

        if not valid_part:
            part_path.unlink(missing_ok=True)
            return ConversionResult(
                source=src,
                output=part_path,
                mode="FAILED",
                verified=False,
                message=f"Part {part_num:02d} gagal verifikasi ffprobe.",
            )

        final_part_size = part_path.stat().st_size
        total_written_bytes += final_part_size
        parts.append(
            SplitPartInfo(
                path=part_path,
                part_number=part_num,
                size_bytes=final_part_size,
                duration_sec=part_dur,
            )
        )

        # Maju berdasarkan durasi aktual part hasil keyframe snap agar 0 frame hilang
        if part_dur <= 0.05:
            break
        start_sec += part_dur

    elapsed_sec = max(time.perf_counter() - t0, 1e-6)
    cpu1, _ = snapshot_rusage()
    cpu_time_sec = max(cpu1 - cpu0, 0.0)
    logical_cores = os.cpu_count() or 1
    cpu_single_core_pct = (cpu_time_sec / elapsed_sec) * 100.0
    cpu_all_cores_pct = min((cpu_time_sec / (elapsed_sec * logical_cores)) * 100.0, 100.0)
    speed_x = src_probe.duration_sec / elapsed_sec

    file_bench = FileBenchmark(
        elapsed_sec=elapsed_sec,
        cpu_time_sec=cpu_time_sec,
        cpu_single_core_pct=cpu_single_core_pct,
        cpu_all_cores_pct=cpu_all_cores_pct,
        input_bytes=src_size,
        output_bytes=total_written_bytes,
        media_duration_sec=src_probe.duration_sec,
        speed_x=speed_x,
    )

    parts_summary = ", ".join(
        f"p{p.part_number:02d}={format_bytes_human(p.size_bytes)}" for p in parts
    )
    return ConversionResult(
        source=src,
        output=parts[0].path if parts else first_part_preview,
        mode="SPLIT",
        verified=True,
        message=(
            f"OK -> {len(parts)} parts [{parts_summary}] | "
            f"{elapsed_sec:.2f}s, {speed_x:.1f}x, ProcCPU {cpu_all_cores_pct:.1f}%"
        ),
        benchmark=file_bench,
        parts=tuple(parts),
    )


def convert_file(
    src: Path,
    target_format: str,
    output_dir: Path,
    *,
    force: bool = False,
    force_reencode: bool = False,
    crf: int = 20,
    max_bytes: int | None = None,
) -> ConversionResult:
    """Convert a media file into output_dir, optionally auto-splitting if size > max_bytes."""
    profile = TARGET_PROFILES[target_format]
    output_dir.mkdir(parents=True, exist_ok=True)
    dst = output_dir / f"{src.stem}.{profile.extension}"
    first_part = output_dir / f"{src.stem}_part01.{profile.extension}"

    if not force:
        if dst.exists():
            return ConversionResult(
                source=src,
                output=dst,
                mode="SKIPPED",
                verified=True,
                message="Output sudah ada (gunakan -f untuk menimpa).",
            )
        if max_bytes is not None and first_part.exists():
            return ConversionResult(
                source=src,
                output=first_part,
                mode="SKIPPED",
                verified=True,
                message=f"{first_part.name} sudah ada (gunakan -f untuk menimpa).",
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

    if not is_valid:
        return ConversionResult(
            source=src,
            output=dst,
            mode="FAILED",
            verified=False,
            message="File hasil gagal verifikasi ffprobe (potensi crash saat preview).",
        )

    output_bytes = dst.stat().st_size

    # Jika hasil konversi melebihi max_bytes (mis. > 4 GB untuk Telegram Premium), langsung potong!
    if max_bytes is not None and output_bytes > max_bytes:
        split_res = split_video_by_size(
            dst,
            output_dir,
            max_bytes,
            force=True,
            stem_override=src.stem,
        )
        if not split_res.verified:
            return split_res

        # Hapus file gabungan >4GB sementara agar SSD tidak dobel ruang
        dst.unlink(missing_ok=True)

        elapsed_sec = max(time.perf_counter() - t0, 1e-6)
        cpu1, _ = snapshot_rusage()
        cpu_time_sec = max(cpu1 - cpu0, 0.0)
        logical_cores = os.cpu_count() or 1
        cpu_single_core_pct = (cpu_time_sec / elapsed_sec) * 100.0
        cpu_all_cores_pct = min((cpu_time_sec / (elapsed_sec * logical_cores)) * 100.0, 100.0)
        speed_x = out_probe.duration_sec / elapsed_sec if out_probe.duration_sec > 0 else 0.0
        parts_total_bytes = sum(p.size_bytes for p in split_res.parts)
        parts_summary = ", ".join(
            f"p{p.part_number:02d}={format_bytes_human(p.size_bytes)}" for p in split_res.parts
        )

        file_bench = FileBenchmark(
            elapsed_sec=elapsed_sec,
            cpu_time_sec=cpu_time_sec,
            cpu_single_core_pct=cpu_single_core_pct,
            cpu_all_cores_pct=cpu_all_cores_pct,
            input_bytes=input_bytes,
            output_bytes=parts_total_bytes,
            media_duration_sec=out_probe.duration_sec,
            speed_x=speed_x,
        )
        return ConversionResult(
            source=src,
            output=split_res.output,
            mode=f"{mode_label}+SPLIT",
            verified=True,
            message=(
                f"OK -> {len(split_res.parts)} parts [{parts_summary}] | "
                f"{elapsed_sec:.2f}s, {speed_x:.1f}x, ProcCPU {cpu_all_cores_pct:.1f}%"
            ),
            benchmark=file_bench,
            parts=split_res.parts,
        )

    elapsed_sec = max(time.perf_counter() - t0, 1e-6)
    cpu1, _ = snapshot_rusage()
    cpu_time_sec = max(cpu1 - cpu0, 0.0)
    logical_cores = os.cpu_count() or 1
    cpu_single_core_pct = (cpu_time_sec / elapsed_sec) * 100.0
    cpu_all_cores_pct = min((cpu_time_sec / (elapsed_sec * logical_cores)) * 100.0, 100.0)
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
