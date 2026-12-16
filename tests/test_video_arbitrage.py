import json
import shutil
import subprocess
from pathlib import Path

import pytest

from video_arbitrage.benchmark import detect_hardware, format_duration
from video_arbitrage.cli import discover_files, main
from video_arbitrage.config import (
    TARGET_PROFILES,
    TELEGRAM_SAFE_MAX_BYTES,
    parse_size_to_bytes,
)
from video_arbitrage.engine import (
    MediaProbe,
    can_smart_remux,
    convert_file,
    probe_media,
    split_video_by_size,
)


def create_synthetic_video(path: Path, *, duration_sec: int = 1, container: str = "mpegts") -> Path:
    """Generate a valid H.264/AAC synthetic test video using ffmpeg."""
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size=640x360:rate=24:duration={duration_sec}",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=stereo",
        "-t",
        str(duration_sec),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-f",
        container,
        str(path),
    ]
    res = subprocess.run(cmd, check=False, capture_output=True, text=True)
    assert res.returncode == 0, f"Gagal membuat dummy video: {res.stderr}"
    return path


def test_parse_size_to_bytes() -> None:
    assert parse_size_to_bytes("4gb") == 4_000_000_000
    assert parse_size_to_bytes("3.9GB") == 3_900_000_000
    assert parse_size_to_bytes("500mb") == 500_000_000
    assert parse_size_to_bytes("1gib") == 1024**3
    assert TELEGRAM_SAFE_MAX_BYTES == 3_900_000_000

    with pytest.raises(ValueError):
        parse_size_to_bytes("invalid_size")


def test_can_smart_remux_logic() -> None:
    mp4_profile = TARGET_PROFILES["mp4"]

    compatible = MediaProbe(video_codec="h264", audio_codec="aac", pix_fmt="yuv420p", duration_sec=5.0)
    bad_codec = MediaProbe(video_codec="mpeg2video", audio_codec="mp2", pix_fmt="yuv420p", duration_sec=5.0)
    bad_pixfmt = MediaProbe(video_codec="h264", audio_codec="aac", pix_fmt="yuv444p", duration_sec=5.0)

    assert can_smart_remux(compatible, mp4_profile) is True
    assert can_smart_remux(bad_codec, mp4_profile) is False
    assert can_smart_remux(bad_pixfmt, mp4_profile) is False


def test_discover_files_by_format_and_all(tmp_path: Path) -> None:
    (tmp_path / "clip1.ts").write_bytes(b"dummy")
    (tmp_path / "clip2.mov").write_bytes(b"dummy")
    (tmp_path / "already.mp4").write_bytes(b"dummy")
    (tmp_path / "notes.txt").write_bytes(b"dummy")

    ts_only = discover_files("ts", "mp4", tmp_path, scan_all=True)
    assert [p.name for p in ts_only] == ["clip1.ts"]

    all_videos = discover_files("all", "mp4", tmp_path, scan_all=True)
    assert [p.name for p in all_videos] == ["clip1.ts", "clip2.mov"]


def test_hardware_detection_and_duration_format() -> None:
    hw = detect_hardware()
    assert hw.logical_cores >= 1
    assert isinstance(hw.cpu_model, str)
    assert format_duration(4.25) == "4.25s"
    assert format_duration(75.5) == "1m 15.5s"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg tidak terpasang")
def test_convert_ts_to_mp4_smart_remux_and_benchmark(tmp_path: Path) -> None:
    src = create_synthetic_video(tmp_path / "sample.ts", duration_sec=1, container="mpegts")
    out_dir = tmp_path / "converted"

    res = convert_file(src, "mp4", out_dir, force=False)
    assert res.verified is True
    assert res.mode == "REMUX"
    assert res.output.exists()
    assert res.output.parent == out_dir
    assert res.benchmark is not None
    assert res.benchmark.elapsed_sec > 0
    assert res.benchmark.speed_x > 0
    assert res.benchmark.output_bytes > 0

    skipped = convert_file(src, "mp4", out_dir, force=False)
    assert skipped.mode == "SKIPPED"


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg tidak terpasang")
def test_split_video_into_multiple_playable_parts(tmp_path: Path) -> None:
    # Buat video MP4 6 detik lalu paksa batas ukuran menjadi ~40% ukuran total agar terbelah menjadi >= 3 part
    src = create_synthetic_video(tmp_path / "movie_big.mp4", duration_sec=6, container="mp4")
    total_size = src.stat().st_size
    cap_bytes = max(int(total_size * 0.42), 10_000)

    out_dir = tmp_path / "converted"
    res = split_video_by_size(src, out_dir, max_bytes=cap_bytes, force=True)

    assert res.verified is True
    assert res.mode == "SPLIT"
    assert len(res.parts) >= 2
    for part in res.parts:
        assert part.path.exists()
        assert part.size_bytes <= cap_bytes
        p_probe = probe_media(part.path)
        assert p_probe.video_codec == "h264"
        assert p_probe.duration_sec > 0


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg tidak terpasang")
def test_cli_convert_with_max_size_auto_split(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = create_synthetic_video(tmp_path / "stream_big.ts", duration_sec=6, container="mpegts")
    cap_bytes = max(int(src.stat().st_size * 0.42), 10_000)
    monkeypatch.chdir(tmp_path)

    report_path = tmp_path / "split_bench.json"
    exit_code = main(
        [
            "convert",
            "stream_big.ts",
            "to",
            "mp4",
            "--max-size",
            f"{cap_bytes}b",
            "--benchmark-json",
            str(report_path),
        ]
    )
    assert exit_code == 0
    assert (tmp_path / "converted" / "stream_big_part01.mp4").exists()
    assert not (tmp_path / "converted" / "stream_big.mp4").exists()

    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["remux_count"] == 1
