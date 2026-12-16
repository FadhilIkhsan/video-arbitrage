"""Zero-dependency 6-subsystem hardware & process-isolated benchmark collector (Linux/WSL2)."""

import json
import os
import platform
import resource
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class HardwareInfo:
    cpu_model: str
    logical_cores: int
    total_ram_gb: float
    gpu_model: str
    npu_model: str
    ssd_model: str
    is_wsl: bool


@dataclass(frozen=True)
class HostTelemetrySnapshot:
    gpu_util_pct: float | None
    npu_util_pct: float | None
    power_source: str
    power_watts: float | None


@dataclass(frozen=True)
class FileBenchmark:
    elapsed_sec: float
    cpu_time_sec: float
    cpu_single_core_pct: float
    cpu_all_cores_pct: float
    input_bytes: int
    output_bytes: int
    media_duration_sec: float
    speed_x: float


@dataclass(frozen=True)
class BatchBenchmark:
    hardware: HardwareInfo
    wall_time_sec: float
    total_cpu_time_sec: float
    avg_cpu_single_core_pct: float
    avg_cpu_all_cores_pct: float
    peak_rss_mb: float
    total_read_mb: float
    total_write_mb: float
    io_throughput_mb_s: float
    total_media_sec: float
    overall_speed_x: float
    gpu_util_pct: float | None
    npu_util_pct: float | None
    power_source: str
    power_watts: float | None
    est_energy_wh: float | None
    remux_count: int
    reencode_count: int
    skipped_count: int
    failed_count: int
    interrupted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def is_wsl_environment() -> bool:
    """Detect whether the current Linux kernel is running under WSL2."""
    return "microsoft" in platform.release().lower()


def _run_powershell_json(ps_script: str, timeout: float = 4.0) -> dict[str, Any]:
    """Run a short PowerShell snippet via WSL interop and parse JSON output safely."""
    if not is_wsl_environment() or shutil.which("powershell.exe") is None:
        return {}
    cmd = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script]
    try:
        res = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)
        if res.returncode != 0 or not res.stdout.strip():
            return {}
        return json.loads(res.stdout.strip())
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
        return {}


def detect_hardware() -> HardwareInfo:
    """Read CPU, RAM, and (on WSL2) host GPU, NPU, and SSD models."""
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

    gpu_model = "N/A (Linux/CI)"
    npu_model = "N/A (Linux/CI)"
    ssd_model = "N/A (Linux/CI)"
    wsl = is_wsl_environment()

    if wsl:
        ps_hw = (
            "$gpu = (Get-CimInstance Win32_VideoController | Select-Object -First 1 -ExpandProperty Name); "
            "$ssd = (Get-CimInstance Win32_DiskDrive | Select-Object -First 1 -ExpandProperty Model); "
            "$npu = (Get-CimInstance Win32_PnPEntity | Where-Object { $_.Name -match 'AI Boost|NPU|Neural' } "
            "| Select-Object -First 1 -ExpandProperty Name); "
            "@{ gpu = $gpu; ssd = $ssd; npu = $(if ($npu) { $npu } else { 'Not Detected' }) } | ConvertTo-Json -Compress"
        )
        host_hw = _run_powershell_json(ps_hw, timeout=5.0)
        if host_hw:
            gpu_model = str(host_hw.get("gpu") or "Unknown GPU")
            npu_model = str(host_hw.get("npu") or "Not Detected")
            ssd_model = str(host_hw.get("ssd") or "Unknown SSD")

    return HardwareInfo(
        cpu_model=cpu_model,
        logical_cores=os.cpu_count() or 1,
        total_ram_gb=total_ram_gb,
        gpu_model=gpu_model,
        npu_model=npu_model,
        ssd_model=ssd_model,
        is_wsl=wsl,
    )


def sample_host_telemetry() -> HostTelemetrySnapshot:
    """Capture host GPU utilization and battery/power draw via Windows interop (WSL2 only)."""
    if not is_wsl_environment():
        return HostTelemetrySnapshot(
            gpu_util_pct=None,
            npu_util_pct=None,
            power_source="N/A (Linux/CI)",
            power_watts=None,
        )

    ps_tel = (
        "$gpuPct = $null; "
        "try { "
        "  $s = (Get-Counter '\\GPU Engine(*)\\Utilization Percentage' -ErrorAction Stop).CounterSamples; "
        "  $gpuPct = [math]::Round(($s | Measure-Object -Property CookedValue -Sum).Sum, 2) "
        "} catch {}; "
        "$pwrSrc = 'AC Power (Plugged In)'; $watts = $null; "
        "try { "
        "  $b = Get-CimInstance -Namespace root\\wmi -ClassName BatteryStatus -ErrorAction Stop | Select-Object -First 1; "
        "  if ($b) { "
        "    if ($b.PowerOnline -eq $false) { $pwrSrc = 'Battery' }; "
        "    if ($b.DischargeRate -gt 0) { $watts = [math]::Round($b.DischargeRate / 1000.0, 2) } "
        "    elseif ($b.ChargeRate -gt 0) { $watts = [math]::Round($b.ChargeRate / 1000.0, 2) } "
        "  } "
        "} catch {}; "
        "@{ gpu_pct = $gpuPct; power_source = $pwrSrc; watts = $watts } | ConvertTo-Json -Compress"
    )
    data = _run_powershell_json(ps_tel, timeout=5.0)
    gpu_val = data.get("gpu_pct")
    watts_val = data.get("watts")

    return HostTelemetrySnapshot(
        gpu_util_pct=float(gpu_val) if isinstance(gpu_val, (int, float)) else None,
        npu_util_pct=0.0,  # FFmpeg CPU/remux pipeline does not dispatch to NPU
        power_source=str(data.get("power_source") or "Unknown"),
        power_watts=float(watts_val) if isinstance(watts_val, (int, float)) else None,
    )


def snapshot_rusage() -> tuple[float, float]:
    """Return (child_cpu_time_sec, child_peak_rss_mb) strictly for child processes."""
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
    """Render a complete 6-subsystem compute & hardware benchmark report."""
    hw = batch.hardware
    if batch.avg_cpu_all_cores_pct < 25.0:
        headroom = "LOW LOAD (CPU headroom masih sangat longgar)"
    elif batch.avg_cpu_all_cores_pct < 70.0:
        headroom = "MODERATE LOAD (utilisasi sehat & terkendali)"
    else:
        headroom = "HIGH COMPUTE LOAD (CPU mendekati saturasi penuh)"

    gpu_str = (
        f"{batch.gpu_util_pct:.1f}% (host snapshot; FFmpeg remux/libx264 = 0% GPU)"
        if batch.gpu_util_pct is not None
        else "N/A (0% used by FFmpeg CPU/remux)"
    )
    npu_str = (
        f"{batch.npu_util_pct:.1f}% (Idle — tidak dipakai oleh FFmpeg)"
        if batch.npu_util_pct is not None
        else "N/A (tidak dipakai oleh FFmpeg)"
    )
    if batch.power_watts is not None and batch.est_energy_wh is not None:
        pwr_str = f"{batch.power_watts:.2f} W ({batch.power_source}) | Est. Energy: {batch.est_energy_wh:.4f} Wh"
    else:
        pwr_str = f"{batch.power_source} (sensor Watt aktif saat mode baterai / Windows WMI)"

    title = "COMPUTE & HARDWARE BENCHMARK REPORT (PARTIAL - INTERRUPTED)" if batch.interrupted else "COMPUTE & HARDWARE BENCHMARK REPORT"

    lines = [
        "",
        "=" * 78,
        title,
        "=" * 78,
        f"  [1] CPU Host     : {hw.cpu_model} ({hw.logical_cores} WSL logical cores)",
        f"      Process CPU  : {batch.total_cpu_time_sec:.2f}s burned | "
        f"{batch.avg_cpu_single_core_pct:.1f}% (1-core equiv) | "
        f"{batch.avg_cpu_all_cores_pct:.2f}% (of {hw.logical_cores} cores) [PROCESS-ONLY]",
        f"  [2] GPU          : {hw.gpu_model}",
        f"      GPU Usage    : {gpu_str}",
        f"  [3] NPU          : {hw.npu_model}",
        f"      NPU Usage    : {npu_str}",
        f"  [4] RAM          : {hw.total_ram_gb:.2f} GB allocated to WSL2",
        f"      Process RAM  : {batch.peak_rss_mb:.1f} MB Peak RSS (FFmpeg/FFprobe only) [PROCESS-ONLY]",
        f"  [5] Disk SSD     : {hw.ssd_model}",
        f"      Process I/O  : Read {batch.total_read_mb:.2f} MB | Write {batch.total_write_mb:.2f} MB | "
        f"Throughput {batch.io_throughput_mb_s:.2f} MB/s [PROCESS-ONLY]",
        f"  [6] Power Usage  : {pwr_str}",
        "-" * 78,
        f"  Wall-Clock Time  : {format_duration(batch.wall_time_sec)} "
        f"(Media: {format_duration(batch.total_media_sec)} | Speed: {batch.overall_speed_x:.1f}x realtime)",
        f"  Mode Breakdown   : REMUX={batch.remux_count} | RE-ENCODE={batch.reencode_count} "
        f"| SKIPPED={batch.skipped_count} | FAILED={batch.failed_count}",
        f"  Compute Verdict  : {headroom}",
        "=" * 78,
    ]
    return "\n".join(lines)
