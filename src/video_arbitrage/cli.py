#!/usr/bin/env python3
"""CLI entrypoint for video-arbitrage."""

import argparse
import sys
from pathlib import Path

from video_arbitrage.config import SUPPORTED_INPUT_FORMATS, TARGET_PROFILES
from video_arbitrage.engine import check_ffmpeg_installed, convert_file


def discover_files(source_spec: str, target_format: str, cwd: Path, *, scan_all: bool) -> list[Path]:
    """Resolve input files from either a format name ('ts', 'all') or explicit file path."""
    lower = source_spec.lower().lstrip(".")

    if lower == "all":
        files = [
            p
            for p in sorted(cwd.iterdir())
            if p.is_file()
            and p.suffix.lower().lstrip(".") in SUPPORTED_INPUT_FORMATS
            and p.suffix.lower().lstrip(".") != target_format
        ]
        return files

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
        description="Smart Remux & Auto-Fallback Video Converter CLI.",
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
    conv.add_argument(
        "--all",
        action="store_true",
        help="Konversi semua file yang cocok di direktori aktif.",
    )
    conv.add_argument(
        "-o",
        "--out-dir",
        type=Path,
        default=Path("converted"),
        help="Folder output hasil konversi (default: ./converted).",
    )
    conv.add_argument("-f", "--force", action="store_true", help="Timpa file output jika sudah ada.")
    conv.add_argument(
        "--reencode",
        action="store_true",
        help="Paksa re-encode H.264/AAC (abaikan Smart Remux).",
    )
    conv.add_argument(
        "--crf",
        type=int,
        default=20,
        help="Kualitas video saat re-encode (default: 20, lebih kecil = lebih tajam).",
    )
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

    ok_count = 0
    skip_count = 0
    fail_count = 0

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
        if result.mode in ("REMUX", "RE-ENCODE"):
            ok_count += 1
        elif result.mode == "SKIPPED":
            skip_count += 1
        else:
            fail_count += 1

    print(f"\n[DONE] Sukses: {ok_count} | Dilewati: {skip_count} | Gagal: {fail_count}")
    return 1 if fail_count > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
