#!/usr/bin/env python3
"""CLI entrypoint for video-arbitrage."""

import argparse
import json
import sys
import time
from pathlib import Path

from video_arbitrage.benchmark import (
    BatchBenchmark,
    detect_hardware,
    format_benchmark_report,
    sample_host_telemetry,
    snapshot_rusage,
)
from video_arbitrage.config import SUPPORTED_INPUT_FORMATS, TARGET_PROFILES
from video_arbitrage.engine import check_ffmpeg_installed, convert_file


def discover_files(source_spec: str, target_format: str, cwd: Path, *, scan_all: bool) -> list[Path]:
    """Resolve input files from either a format name ('ts', 'all') or explicit file path."""
    lower = source_spec.lower().lstrip(".")

    if lower == "all":
        return [
            p
            for p in sorted(cwd.iterdir())
            if p.is_file()
            and p.suffix.lower().lstrip(".") in SUPPORTED_INPUT_FORMATS
            and p.suffix.lower().lstrip(".") != target_format
        ]

    if lower in SUPPORTED_INPUT_FORMATS:
        if not scan_all:
            print(
                f"[INFO] Memindai semua file '.{lower}' di direktori aktif "
                f"(tip: bisa juga tambahkan --all secara eksplisit)."
            )
        return [
            p
            for p in sorted(cwd.iterdir())
            if p.is_file() and p.suffix.lower() == f".{lower}"
        ]

    explicit = Path(source_spec).expanduser()
    if not explicit.is_absolute():
        explicit = cwd / explicit
    if not explicit.exists() or not explicit.is_file():
        print(f"[ERROR] File atau format tidak ditemukan: {source_spec}", file=sys.stderr)
        sys.exit(1)
    return [explicit]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="video-arbitrage",
        description="Smart Remux & Auto-Fallback Video Converter CLI with 6-Subsystem Benchmark.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    conv = sub.add_parser(
        "convert",
        help="Konversi video: video-arbitrage convert <ts|mov|all|file.ts> to <mp4> [--all]",
    )
    conv.add_argument("source", help="Format asal (ts, mov, all) atau path file spesifik.")
    conv.add_argument("to_keyword", choices=("to",), help="Kata penghubung wajib: 'to'.")
    conv.add_argument(
        "target",
        type=str.lower,
        choices=tuple(TARGET_PROFILES.keys()),
        help="Format tujuan (mp4, mov, mkv).",
    )
    conv.add_argument("--all", action="store_true", help="Konversi semua file cocok di direktori aktif.")
    conv.add_argument("-o", "--out-dir", type=Path, default=Path("converted"), help="Folder output.")
    conv.add_argument("-f", "--force", action="store_true", help="Timpa file output jika sudah ada.")
    conv.add_argument("--reencode", action="store_true", help="Paksa re-encode H.264/AAC.")
    conv.add_argument("--crf", type=int, default=20, help="Kualitas video saat re-encode (default: 20).")
    conv.add_argument("--no-benchmark", action="store_true", help="Sembunyikan laporan benchmark.")
    conv.add_argument("--benchmark-json", type=Path, default=None, help="Simpan benchmark ke file JSON.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        check_ffmpeg_installed()
    except RuntimeError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    cwd = Path.cwd()
    files = discover_files(args.source, args.target, cwd, scan_all=args.all)
    if not files:
        print(f"[WARN] Tidak ada file yang cocok untuk '{args.source}' di {cwd}")
        return 0

    out_dir = args.out_dir if args.out_dir.is_absolute() else cwd / args.out_dir
    print(f"[*] Target output folder : {out_dir}")
    print(f"[*] Total file diproses  : {len(files)}\n")

    hardware = detect_hardware()
    batch_t0 = time.perf_counter()
    batch_cpu0, _ = snapshot_rusage()

    remux_count = 0
    reencode_count = 0
    skip_count = 0
    fail_count = 0
    total_input_bytes = 0
    total_output_bytes = 0
    total_media_sec = 0.0
    interrupted = False

    try:
        for idx, src in enumerate(files, start=1):
            result = convert_file(
                src,
                args.target,
                out_dir,
                force=args.force,
                force_reencode=args.reencode,
                crf=args.crf,
            )
            tag = f"[{idx}/{len(files)}] [{result.mode}]"
            print(f"  {tag:<18} {src.name} -> {result.output.name} | {result.message}")

            if result.mode == "REMUX":
                remux_count += 1
            elif result.mode == "RE-ENCODE":
                reencode_count += 1
            elif result.mode == "SKIPPED":
                skip_count += 1
            else:
                fail_count += 1

            if result.benchmark is not None:
                total_input_bytes += result.benchmark.input_bytes
                total_output_bytes += result.benchmark.output_bytes
                total_media_sec += result.benchmark.media_duration_sec
    except KeyboardInterrupt:
        interrupted = True
        print("\n[WARN] Dibatalkan oleh user (Ctrl+C). Menyusun laporan benchmark parsial...")

    wall_time_sec = max(time.perf_counter() - batch_t0, 1e-6)
    batch_cpu1, peak_rss_mb = snapshot_rusage()
    total_cpu_time_sec = max(batch_cpu1 - batch_cpu0, 0.0)
    avg_cpu_single_core_pct = (total_cpu_time_sec / wall_time_sec) * 100.0
    avg_cpu_all_cores_pct = min(
        (total_cpu_time_sec / (wall_time_sec * hardware.logical_cores)) * 100.0,
        100.0,
    )
    total_read_mb = total_input_bytes / (1024 * 1024)
    total_write_mb = total_output_bytes / (1024 * 1024)
    overall_speed_x = total_media_sec / wall_time_sec if total_media_sec > 0 else 0.0
    io_throughput_mb_s = (total_read_mb + total_write_mb) / wall_time_sec

    host_tel = sample_host_telemetry()
    est_energy_wh = (
        (host_tel.power_watts * wall_time_sec) / 3600.0
        if host_tel.power_watts is not None
        else None
    )

    ok_count = remux_count + reencode_count
    print(f"\n[DONE] Sukses: {ok_count} | Dilewati: {skip_count} | Gagal: {fail_count}")

    batch_bench = BatchBenchmark(
        hardware=hardware,
        wall_time_sec=wall_time_sec,
        total_cpu_time_sec=total_cpu_time_sec,
        avg_cpu_single_core_pct=avg_cpu_single_core_pct,
        avg_cpu_all_cores_pct=avg_cpu_all_cores_pct,
        peak_rss_mb=peak_rss_mb,
        total_read_mb=total_read_mb,
        total_write_mb=total_write_mb,
        io_throughput_mb_s=io_throughput_mb_s,
        total_media_sec=total_media_sec,
        overall_speed_x=overall_speed_x,
        gpu_util_pct=host_tel.gpu_util_pct,
        npu_util_pct=host_tel.npu_util_pct,
        power_source=host_tel.power_source,
        power_watts=host_tel.power_watts,
        est_energy_wh=est_energy_wh,
        remux_count=remux_count,
        reencode_count=reencode_count,
        skipped_count=skip_count,
        failed_count=fail_count,
        interrupted=interrupted,
    )

    if not args.no_benchmark:
        print(format_benchmark_report(batch_bench))

    if args.benchmark_json is not None:
        json_path = args.benchmark_json if args.benchmark_json.is_absolute() else cwd / args.benchmark_json
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(batch_bench.to_dict(), indent=2), encoding="utf-8")
        print(f"[OK] Benchmark JSON tersimpan -> {json_path}")

    if interrupted:
        return 130
    return 1 if fail_count > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
