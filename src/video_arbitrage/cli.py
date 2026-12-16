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
from video_arbitrage.config import (
    SUPPORTED_INPUT_FORMATS,
    TARGET_PROFILES,
    TELEGRAM_SAFE_MAX_BYTES,
    format_bytes_human,
    parse_size_to_bytes,
)
from video_arbitrage.engine import (
    check_ffmpeg_installed,
    convert_file,
    split_video_by_size,
)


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


def resolve_max_bytes(max_size_arg: str | None, telegram_flag: bool) -> int | None:
    """Resolve optional byte ceiling from --max-size or --telegram."""
    if max_size_arg is not None:
        try:
            return parse_size_to_bytes(max_size_arg)
        except ValueError as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            sys.exit(1)
    if telegram_flag:
        return TELEGRAM_SAFE_MAX_BYTES
    return None


def _add_common_output_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-o", "--out-dir", type=Path, default=Path("converted"), help="Folder output.")
    parser.add_argument("-f", "--force", action="store_true", help="Timpa file output jika sudah ada.")
    parser.add_argument("--no-benchmark", action="store_true", help="Sembunyikan laporan benchmark.")
    parser.add_argument("--benchmark-json", type=Path, default=None, help="Simpan benchmark ke JSON.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="video-arbitrage",
        description="Smart Remux, Telegram Auto-Split, & 6-Subsystem Benchmark CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # Subcommand 1: convert
    conv = sub.add_parser(
        "convert",
        help="Konversi video (dan potong otomatis jika > batas ukuran): convert <src> to <mp4>",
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
    conv.add_argument("--reencode", action="store_true", help="Paksa re-encode H.264/AAC.")
    conv.add_argument("--crf", type=int, default=20, help="Kualitas video saat re-encode (default: 20).")
    conv.add_argument(
        "--max-size",
        type=str,
        default=None,
        help="Potong otomatis jika hasil melebihi ukuran (misal: 4gb, 3.9gb, 500mb).",
    )
    conv.add_argument(
        "--telegram",
        action="store_true",
        help="Aktifkan batas aman Telegram Premium (3.90 GB / < 4,000 MiB) untuk auto-split.",
    )
    _add_common_output_flags(conv)

    # Subcommand 2: split (khusus potong file video pilihan tanpa konversi ulang)
    spl = sub.add_parser(
        "split",
        help="Potong langsung 1 atau lebih video pilihan menjadi part <= batas ukuran (default: 3.90 GB).",
    )
    spl.add_argument("files", nargs="+", type=Path, help="Daftar file video yang ingin dipotong.")
    spl.add_argument(
        "--max-size",
        type=str,
        default=None,
        help="Batas ukuran per part (default: 3.9gb; contoh lain: 4gb, 3.9gb, 50mb).",
    )
    spl.add_argument(
        "--telegram",
        action="store_true",
        help="Gunakan batas aman Telegram Premium (3.90 GB).",
    )
    _add_common_output_flags(spl)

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
    out_dir = args.out_dir if args.out_dir.is_absolute() else cwd / args.out_dir

    if args.command == "convert":
        files = discover_files(args.source, args.target, cwd, scan_all=args.all)
        if not files:
            print(f"[WARN] Tidak ada file yang cocok untuk '{args.source}' di {cwd}")
            return 0
        max_bytes = resolve_max_bytes(args.max_size, args.telegram)
    else:
        files = []
        for raw_p in args.files:
            resolved = raw_p.expanduser() if raw_p.is_absolute() else (cwd / raw_p)
            if not resolved.exists() or not resolved.is_file():
                print(f"[ERROR] File tidak ditemukan: {raw_p}", file=sys.stderr)
                return 1
            files.append(resolved)
        max_bytes = resolve_max_bytes(args.max_size, args.telegram) or TELEGRAM_SAFE_MAX_BYTES

    print(f"[*] Target output folder : {out_dir}")
    print(f"[*] Total file diproses  : {len(files)}")
    if max_bytes is not None:
        print(f"[*] Batas ukuran / part  : {format_bytes_human(max_bytes)}")
    print()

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
            if args.command == "convert":
                result = convert_file(
                    src,
                    args.target,
                    out_dir,
                    force=args.force,
                    force_reencode=args.reencode,
                    crf=args.crf,
                    max_bytes=max_bytes,
                )
            else:
                assert max_bytes is not None
                result = split_video_by_size(
                    src,
                    out_dir,
                    max_bytes,
                    force=args.force,
                )

            tag = f"[{idx}/{len(files)}] [{result.mode}]"
            print(f"  {tag:<22} {src.name} -> {result.output.name} | {result.message}")

            if result.mode.startswith("REMUX") or result.mode == "SPLIT":
                remux_count += 1
            elif result.mode.startswith("RE-ENCODE"):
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
