[![CI — Lint & Test](https://github.com/FadhilIkhsan/video-arbitrage/actions/workflows/ci.yml/badge.svg)]([https://github.com/FadhilIkhsan/video-arbitrage/actions/workflows/ci.yml](https://github.com/FadhilIkhsan/video-arbitrage/actions/workflows/ci.yml))

# video-arbitrage

Fast, lossless-first (**Smart Remux**) video converter CLI for Ubuntu WSL2 with automatic re-encode fallback, `ffprobe` post-conversion integrity verification, and isolated `./converted/` output.

## Usage (From Any Directory)
```zsh
# Convert all .ts files in current folder to ./converted/*.mp4
video-arbitrage convert ts to mp4 --all

# Convert ALL supported video formats (.ts, .mov, .mkv, etc.) to ./converted/*.mp4
video-arbitrage convert all to mp4 --all

# Convert a single file
video-arbitrage convert "recording 01.ts" to mp4

# Force re-encode (if preview fails) + overwrite
video-arbitrage convert ts to mp4 --all --reencode --crf 22 -f
```

## Development & Quality Gate
```zsh
make check
```
