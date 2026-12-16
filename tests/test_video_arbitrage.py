import json
import shutil
import subprocess
from pathlib import Path

import pytest

from video_arbitrage.benchmark import detect_hardware, format_duration
from video_arbitrage.cli import discover_files, main
from video_arbitrage.config import TARGET_PROFILES
from video_arbitrage.engine import MediaProbe, can_smart_remux, convert_file


def create_synthetic_ts(path: Path) -> Path:
    """Generate a valid 1-second H.264/AAC .ts test video using ffmpeg."""
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=c=blue:s=320x240:d=1",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=44100:cl=stereo",
        "-t",
        "1",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-f",
        "mpegts",
        str(path),
    ]
    res = subprocess.run(cmd, check=False, capture_output=True, text=True)
    assert res.returncode == 0, f"Gagal membuat dummy TS: {res.stderr}"
    return path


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
    src = create_synthetic_ts(tmp_path / "sample.ts")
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
def test_cli_benchmark_json_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    create_synthetic_ts(tmp_path / "bench.ts")
    monkeypatch.chdir(tmp_path)
    report_path = tmp_path / "bench_report.json"

    exit_code = main(
        ["convert", "ts", "to", "mp4", "--all", "--benchmark-json", str(report_path)]
    )
    assert exit_code == 0
    assert report_path.exists()

    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["remux_count"] == 1
    assert data["wall_time_sec"] > 0
    assert data["hardware"]["logical_cores"] >= 1
