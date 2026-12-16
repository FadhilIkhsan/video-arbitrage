"""Zero-dependency hardware & compute benchmark collector for Linux/WSL2."""

import os
import platform
import resource
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class HardwareInfo:
    cpu_model: str
    logical_cores: int
    total_ram_gb: float


@dataclass(frozen=True)
class FileBenchmark:
    elapsed_sec: float
    cpu_time_sec: float
    cpu_system_pct: float
    input_bytes: int
    output_bytes: int
    media_duration_sec: float
    speed_x: float


@dataclass(frozen=True)
class BatchBenchmark:
    hardware: HardwareInfo
    wall_time_sec: float
    total_cpu_time_sec: float
    avg_cpu_system_pct: float
    peak_rss_mb: float
    total_input_mb: float
    total_output_mb: float
    total_media_sec: float
    overall_speed_x: float
    io_throughput_mb_s: float
    remux_count: int
    reencode_count: int
    skipped_count: int
    failed_count: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_hardware() -> HardwareInfo:
    """Read host CPU model, logical core count, and total memory from /proc."""
    cpu_model = platform.processor() or "Unknown CPU"
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                _, _, value = line.partition(":")
                if value.strip():
                    cpu_model = value.strip()
                    break

    total_ram_gb = 0.0
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    total_ram_gb = round(int(parts[1]) / (1024 * 1024), 2)
                break

    return HardwareInfo(
        cpu_model=cpu_model,
        logical_cores=os.cpu_count() or 1,
        total_ram_gb=total_ram_gb,
    )


def snapshot_rusage() -> tuple[float, float]:
    """Return (child_cpu_time_sec, child_peak_rss_mb) for subprocesses."""
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu_sec = usage.ru_utime + usage.ru_stime
    peak_rss_mb = usage.ru_maxrss / 1024.0
    return cpu_sec, peak_rss_mb


def format_duration(seconds: float) -> str:
    """Format seconds into human-readable string (e.g. 1m 12.4s or 4.32s)."""
    if seconds < 60:
        return f"{seconds:.2f}s"
    mins, rem = divmod(seconds, 60)
    if mins < 60:
        return f"{int(mins)}m {rem:.1f}s"
    hours, mins = divmod(mins, 60)
    return f"{int(hours)}h {int(mins)}m {rem:.1f}s"


def format_benchmark_report(batch: BatchBenchmark) -> str:
    """Render a structured terminal benchmark summary."""
    hw = batch.hardware
    if batch.avg_cpu_system_pct < 25.0:
        headroom = "LOW LOAD (CPU headroom masih sangat longgar)"
    elif batch.avg_cpu_system_pct < 70.0:
        headroom = "MODERATE LOAD (utilisasi sehat & terkendali)"
    else:
        headroom = "HIGH COMPUTE LOAD (CPU mendekati saturasi penuh)"

    lines = [
        "",
        "=" * 72,
        "COMPUTE & PERFORMANCE BENCHMARK REPORT",
        "=" * 72,
        f"  CPU Host         : {hw.cpu_model} ({hw.logical_cores} logical cores)",
        f"  RAM Allocated    : {hw.total_ram_gb:.2f} GB (WSL2/Linux visible)",
        "-" * 72,
        f"  Wall-Clock Time  : {format_duration(batch.wall_time_sec)}",
        f"  Total Media Dur  : {format_duration(batch.total_media_sec)}",
        f"  Processing Speed : {batch.overall_speed_x:.1f}x realtime",
        "-" * 72,
        f"  CPU Time Burned  : {batch.total_cpu_time_sec:.2f}s (user + sys)",
        f"  Avg System CPU   : {batch.avg_cpu_system_pct:.2f}% of {hw.logical_cores} cores",
        f"  Peak FFmpeg RAM  : {batch.peak_rss_mb:.1f} MB",
        f"  Data Processed   : {batch.total_input_mb:.2f} MB -> {batch.total_output_mb:.2f} MB",
        f"  I/O Throughput   : {batch.io_throughput_mb_s:.2f} MB/s",
        f"  Mode Breakdown   : REMUX={batch.remux_count} | RE-ENCODE={batch.reencode_count} "
        f"| SKIPPED={batch.skipped_count} | FAILED={batch.failed_count}",
        "-" * 72,
        f"  Compute Verdict  : {headroom}",
        "=" * 72,
    ]
    return "\n".join(lines)
