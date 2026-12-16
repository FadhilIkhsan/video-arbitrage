"""Format registry, codec profiles, and size threshold parser for video-arbitrage."""

import re
from dataclasses import dataclass

SUPPORTED_INPUT_FORMATS: set[str] = {
    "ts",
    "mov",
    "mkv",
    "webm",
    "avi",
    "flv",
    "m4v",
    "mp4",
}

# 3.90 GB (3,900,000,000 bytes) memberikan margin aman ~294 MB di bawah plafon
# Telegram Premium (4,000 MiB = 4,194,304,000 bytes) terhadap overhead header MP4.
TELEGRAM_SAFE_MAX_BYTES: int = 3_900_000_000

_SIZE_PATTERN = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(b|kb|mb|gb|kib|mib|gib)?\s*$", re.IGNORECASE)

_UNIT_MULTIPLIERS: dict[str, int] = {
    "b": 1,
    "kb": 1_000,
    "mb": 1_000**2,
    "gb": 1_000**3,
    "kib": 1024,
    "mib": 1024**2,
    "gib": 1024**3,
}


def parse_size_to_bytes(spec: str) -> int:
    """Parse human-readable size strings (e.g. '4gb', '3.9gb', '500mb', '3900mib') into bytes."""
    match = _SIZE_PATTERN.match(spec)
    if not match:
        msg = (
            f"Format ukuran tidak valid: '{spec}'. "
            "Gunakan contoh seperti: 4gb, 3.9gb, 500mb, atau 3900mib."
        )
        raise ValueError(msg)

    value = float(match.group(1))
    unit = (match.group(2) or "b").lower()
    total_bytes = int(value * _UNIT_MULTIPLIERS[unit])
    if total_bytes <= 0:
        msg = f"Ukuran batas harus lebih besar dari 0 byte: '{spec}'"
        raise ValueError(msg)
    return total_bytes


def format_bytes_human(num_bytes: int) -> str:
    """Format byte count into both decimal GB/MB and binary GiB/MiB for clarity."""
    if num_bytes >= 1_000**3:
        dec = f"{num_bytes / (1_000**3):.2f} GB"
        bin_val = f"{num_bytes / (1024**3):.2f} GiB"
        return f"{dec} ({bin_val})"
    if num_bytes >= 1_000**2:
        dec = f"{num_bytes / (1_000**2):.2f} MB"
        bin_val = f"{num_bytes / (1024**2):.2f} MiB"
        return f"{dec} ({bin_val})"
    return f"{num_bytes / 1024:.1f} KB"


@dataclass(frozen=True)
class TargetProfile:
    extension: str
    remux_video_codecs: frozenset[str]
    remux_audio_codecs: frozenset[str]
    fallback_video_codec: str
    fallback_audio_codec: str
    extra_output_args: tuple[str, ...] = ()


TARGET_PROFILES: dict[str, TargetProfile] = {
    "mp4": TargetProfile(
        extension="mp4",
        remux_video_codecs=frozenset({"h264", "hevc", "av1"}),
        remux_audio_codecs=frozenset({"aac", "mp3"}),
        fallback_video_codec="libx264",
        fallback_audio_codec="aac",
        extra_output_args=("-movflags", "+faststart"),
    ),
    "mov": TargetProfile(
        extension="mov",
        remux_video_codecs=frozenset({"h264", "hevc", "prores"}),
        remux_audio_codecs=frozenset({"aac", "pcm_s16le", "pcm_s24le"}),
        fallback_video_codec="libx264",
        fallback_audio_codec="aac",
        extra_output_args=("-movflags", "+faststart"),
    ),
    "mkv": TargetProfile(
        extension="mkv",
        remux_video_codecs=frozenset({"h264", "hevc", "vp9", "av1"}),
        remux_audio_codecs=frozenset({"aac", "opus", "mp3", "flac", "ac3"}),
        fallback_video_codec="libx264",
        fallback_audio_codec="aac",
    ),
}
