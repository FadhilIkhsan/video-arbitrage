[![CI — Lint & Test](https://github.com/FadhilIkhsan/video-arbitrage/actions/workflows/ci.yml/badge.svg)](https://github.com/FadhilIkhsan/video-arbitrage/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)
![Zero Runtime Deps](https://img.shields.io/badge/runtime%20dependencies-zero-brightgreen.svg)
![Platform WSL2 Ubuntu](https://img.shields.io/badge/platform-Ubuntu%20%2F%20WSL2-orange.svg)

# video-arbitrage

**`video-arbitrage`** adalah utilitas CLI (Command-Line Interface) berbasis Python 3.12 + FFmpeg untuk mengonversi file video secara cepat, deterministik, dan super hemat resource dari direktori mana saja di terminal Ubuntu / WSL2.

Dirancang dengan pendekatan **Smart Remux (Lossless-First)**, **Auto-Fallback Re-Encode**, dan **Post-Conversion Integrity Verification (`ffprobe`)** untuk mencegah file `.mp4` hasil konversi mengalami *crash* atau gagal *preview* di Windows Explorer.

---

## 📊 Real-World Benchmark

Pengujian langsung pada batch **43 file `.ts`** (durasi bervariasi dari `58.4s` hingga `3,563.3s` / ~1 jam per file, termasuk *edge case* video tanpa trek audio `h264/no-audio`) pada **Windows 11 26H2 (WSL2 Ubuntu 24.04)**:

| Metrik Pengujian | Hasil Aktual (`video-arbitrage`) | Keterangan Teknis |
| :--- | :--- | :--- |
| **Total File Diproses** | **43 file `.ts` → `.mp4`** | Seluruh file berspasi, tanda baca, & karakter Unicode diproses aman. |
| **Tingkat Keberhasilan** | **43 / 43 Sukses (0 Gagal)** | 100% lolos verifikasi integritas `ffprobe` pasca-konversi. |
| **Mode Eksekusi** | **43 / 43 `[REMUX]`** | Zero penurunan kualitas (bitstream H.264/AAC disalin utuh). |
| **Konsumsi CPU** | **~6.7% CPU usage** | Jauh lebih ringan dibanding converter GUI desktop karena murni I/O remux. |
| **Keamanan File Asli** | **100% Tidak Tersentuh** | Seluruh output diisolasi rapi di subfolder `./converted/`. |

---

## ✨ Fitur Utama

1. **Smart Remux (Lossless-First):**
   Memeriksa codec video, audio, dan *pixel format* via `ffprobe`. Jika sudah kompatibel dengan kontainer tujuan (misal `h264`/`hevc` + `aac` + `yuv420p`), `ffmpeg` langsung melakukan *remux* (`-c copy -movflags +faststart`) + filter bitstream `aac_adtstoasc` untuk `.ts` dalam hitungan detik.
2. **Automatic Re-Encode Fallback:**
   Jika codec asal tidak kompatibel, *pixel format* bukan `yuv420p` (penyebab umum layar hitam di Windows preview), atau *remux* gagal karena bitstream korup, engine otomatis beralih ke *re-encode* universal (`libx264` + `yuv420p` + `aac`).
3. **Anti-Crash Post-Verification:**
   Setiap file output otomatis dipindai ulang oleh `ffprobe` untuk memastikan stream video valid dan durasi `> 0` detik. File korup langsung ditandai `[FAILED]` di terminal.
4. **Isolated Output (`./converted/`):**
   File hasil selalu disimpan di subfolder `./converted/` di dalam direktori aktif agar lo bisa melakukan *crosscheck* preview dengan aman tanpa mencampur atau menimpa file asli.
5. **Scalable Format Registry:**
   Arsitektur profil format terpusat di `config.py` memudahkan ekspansi ke `.mov`, `.mkv`, `.webm`, `.avi`, dan `.flv` tanpa membongkar logika inti.
6. **Zero Runtime Dependencies:**
   Kode produksi hanya memakai *Python Standard Library* + binary `ffmpeg`/`ffprobe` sistem—startup instan dan bebas konflik library.

---

## 🗂️ Struktur Direktori & Penjelasan File

```text
video-arbitrage/
├── .github/
│   └── workflows/
│       └── ci.yml                  # GitHub Actions CI: install ffmpeg -> Ruff -> YAML -> Pytest
├── src/
│   └── video_arbitrage/
│       ├── __init__.py             # Metadata paket & versi (__version__)
│       ├── config.py               # Format Registry (ekstensi input & profil codec target)
│       ├── engine.py               # Inti FFprobe inspector, Smart Remux, Fallback, & Post-Verify
│       └── cli.py                  # Parser argumen CLI: `convert <src> to <dst> [flags]`
├── tests/
│   └── test_video_arbitrage.py     # Unit test + real end-to-end test (.ts -> .mp4 via ffmpeg)
├── Makefile                        # Shortcut kualitas lokal: make check, make lint, make test
├── requirements-dev.txt            # Dependensi pengembangan saja (pytest, ruff, pyyaml)
├── .gitignore                      # Blokir .venv/, cache, converted/, dan file video mentah
└── README.md                       # Dokumentasi utama repositori
```

### Alur Eksekusi Internal (`engine.py`)
```text
Input File (.ts / .mov / ...)
   │
   ▼
[1] ffprobe Inspector ──► Cek video_codec, audio_codec, pix_fmt
   │
   ├── Kompatibel & yuv420p? ──► [2A] Smart Remux (-c copy + faststart)
   │                                    │
   │                                    └── Gagal? ──► Auto-Fallback ke [2B]
   │
   └── Tidak Kompatibel / --reencode ──► [2B] Re-Encode (libx264 + yuv420p + aac)
                                               │
                                               ▼
                                 [3] Post-Conversion ffprobe Verify
                                               │
                                               ▼
                                 ./converted/<nama_file>.mp4
```

---

## 📋 Requirements

### Runtime (Wajib untuk Pemakaian Harian)
* **OS:** Ubuntu 22.04 / 24.04 LTS (Native Linux atau Windows 11 WSL2)
* **Python:** `3.12+`
* **FFmpeg Suite:** `ffmpeg` dan `ffprobe` terpasang di sistem

### Development (Opsional untuk Testing & Kontribusi)
* `pytest>=9.0.0` (Automated Testing)
* `ruff>=0.17.0` (Linter & Formatter)
* `pyyaml>=6.0.0` (Validasi YAML GitHub Actions)

---

## 🛠️ Instalasi & Setup Global CLI

### 1. Install FFmpeg & Clone Repo
```zsh
sudo apt update && sudo apt install -y ffmpeg
git clone https://github.com/FadhilIkhsan/video-arbitrage.git ~/projects/sandbox/video-arbitrage
cd ~/projects/sandbox/video-arbitrage
```

### 2. Setup Virtual Environment (Dev Tools)
```zsh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
```

### 3. Pasang Wrapper Global (`~/scripts/video-arbitrage`)
Agar perintah `video-arbitrage` bisa dipanggil dari direktori mana pun (termasuk `/mnt/c/Users/...`):

```zsh
mkdir -p ~/scripts
cat << 'EOF' > ~/scripts/video-arbitrage
#!/usr/bin/env bash
set -euo pipefail
PYTHONPATH="$HOME/projects/sandbox/video-arbitrage/src" \
  exec "$HOME/projects/sandbox/video-arbitrage/.venv/bin/python" \
       -m video_arbitrage.cli "$@"
EOF

chmod +x ~/scripts/video-arbitrage
```

Pastikan `~/scripts` sudah ada di `$PATH` (`~/.zshrc` atau `~/.bashrc`):
```zsh
export PATH="$HOME/scripts:$PATH"
```

Reload shell & verifikasi:
```zsh
source ~/.zshrc && rehash
which video-arbitrage
```

---

## 🚀 Cara Penggunaan (Dari Direktori Mana Saja)

Sintaks dasar:
```zsh
video-arbitrage convert <source> to <target> [options]
```

### Contoh Pemakaian Harian
```zsh
# 1. Konversi SEMUA file .ts di folder aktif ke ./converted/*.mp4
video-arbitrage convert ts to mp4 --all

# 2. Konversi SEMUA format video yang didukung (.ts, .mov, .mkv, dll.) ke ./converted/*.mp4
video-arbitrage convert all to mp4 --all

# 3. Konversi 1 file spesifik (bungkus tanda kutip jika nama file berspasi)
video-arbitrage convert "recording 01.ts" to mp4

# 4. Paksa re-encode jika ada file bandel gagal preview di Windows + timpa output lama
video-arbitrage convert "recording 01.ts" to mp4 --reencode --crf 20 -f

# 5. Buka folder hasil konversi langsung di Windows Explorer untuk cek preview
explorer.exe converted
```

### Daftar Lengkap Flag & Opsi

| Flag / Argumen | Default | Fungsi |
| :--- | :--- | :--- |
| `<source>` | *(Wajib)* | Format asal (`ts`, `mov`, `mkv`, `all`) atau path 1 file spesifik. |
| `to <target>` | *(Wajib)* | Format tujuan (`mp4`, `mov`, `mkv`). |
| `--all` | `False` | Memindai & mengonversi seluruh file yang cocok di direktori aktif. |
| `-o, --out-dir` | `./converted` | Menentukan folder tujuan output kustom. |
| `-f, --force` | `False` | Menimpa file output jika sudah ada (default: `SKIPPED` demi keamanan). |
| `--reencode` | `False` | Mengabaikan Smart Remux dan memaksa *re-encode* (`libx264` + `aac`). |
| `--crf <int>` | `20` | Kualitas video saat *re-encode* (rentang ideal `18–24`; makin kecil = makin tajam). |

---

## 🖱️ Integrasi Klik Kanan Windows Explorer → Ubuntu Zsh

Agar lo bisa klik kanan folder video mana pun di Windows Explorer → pilih **Open in Terminal** → langsung ketik `video-arbitrage convert ts to mp4 --all`:

1. Buka **Windows Terminal** → tekan **`Ctrl + ,`** (Settings).
2. **Startup → Default profile:** Pilih **`Ubuntu-24.04`**.
3. **Profiles → `Ubuntu-24.04` → Starting directory:**
   * Centang **`Use parent process directory`** (jangan ketik path manual di kolom teks).
4. Klik **Save**.

---


## ⏱️ Built-In Compute & Hardware Benchmark (`v1.1.0`)

Setiap eksekusi `video-arbitrage convert` secara otomatis menampilkan laporan performa perangkat keras (CPU model, logical cores, wall-clock time, total CPU time user+sys, rata-rata utilisasi CPU %, peak RAM FFmpeg, I/O throughput MB/s, dan kecepatan *realtime multiplier*).

```zsh
# Jalankan konversi + simpan laporan benchmark terstruktur ke JSON
video-arbitrage convert ts to mp4 --all --benchmark-json acer_benchmark.json

# Sembunyikan ringkasan benchmark jika butuh output ringkas
video-arbitrage convert ts to mp4 --all --no-benchmark
```

---

## 🧪 Development, Testing, & CI/CD

Sebelum melakukan `git push` atau menambah fitur baru, selalu jalankan gerbang kualitas lokal:

```zsh
make check      # Menjalankan Ruff linter + Validasi YAML + Pytest (real ffmpeg TS->MP4)
make lint-fix   # Auto-fix error gaya kode / urutan import via Ruff
make clean      # Bersihkan cache __pycache__, .pytest_cache, .ruff_cache
```

Setiap *push* atau *Pull Request* ke branch `main` otomatis diverifikasi oleh **GitHub Actions** (`.github/workflows/ci.yml`) yang menginstal `ffmpeg`, menjalankan `ruff check .`, dan mengeksekusi seluruh `pytest` suite di `ubuntu-latest`.

---

## 🛡️ Troubleshooting

| Masalah | Penyebab | Solusi |
| :--- | :--- | :--- |
| `zsh: command not found: video-arbitrage` | `~/scripts` belum masuk `$PATH` atau hash Zsh belum di-refresh. | Pastikan `export PATH="$HOME/scripts:$PATH"` ada di `~/.zshrc`, lalu jalankan `source ~/.zshrc && rehash`. |
| File `.mp4` hasil remux tidak muncul preview / layar hitam | Codec/pixel format asal tidak didukung player bawaan Windows. | Jalankan ulang file tersebut dengan `--reencode -f` (otomatis memaksa `libx264` + `yuv420p`). |
| `chdir(...) failed 2` saat buka Windows Terminal | Kolom *Starting directory* di Windows Terminal terisi teks path yang tidak valid. | Centang **`Use parent process directory`** dan kosongkan teks path manual. |
| Nama file berspasi / simbol error di Zsh | Argumen tidak dibungkus tanda kutip. | Bungkus nama file dengan tanda kutip ganda: `"nama file.ts"`. |

---

## 🗺️ Roadmap Pengembangan (Scale-Up Plan)

Pengembangan dilakukan bertahap berdasarkan kebutuhan nyata (*demand-driven*):

- [x] **v1.0.0 — Core Engine & CI:** Smart Remux + Auto-Fallback + `ffprobe` verify + `./converted/` isolation + GitHub Actions CI.
- [ ] **v1.1.0 — Packaging Modern (`pyproject.toml` + `uv`):** Migrasi dari wrapper bash manual ke `[project.scripts]` agar instalasi cukup 1 perintah (`uv tool install --editable .`).
- [ ] **v1.2.0 — Parallel Batch Processing:** Dukungan `--workers <N>` (`concurrent.futures.ThreadPoolExecutor`) untuk memproses puluhan file secara paralel saat *re-encode*.
- [ ] **v1.3.0 — Extended Format & Preset Profiles:** Dukungan preset `.mov` (ProRes/iPhone HEVC), ekstraksi audio (`to mp3`/`wav`), dan flag `--dry-run` (simulasi tanpa menulis file).
- [ ] **v1.4.0 — Interactive Picker (`fzf`):** Flag `--pick` untuk memilih file tertentu secara interaktif di terminal.
- [ ] **v2.0.0 — Hardware Acceleration (Opsional):** Deteksi otomatis GPU (`h264_nvenc` / `vaapi`) untuk mempercepat *re-encode* batch besar.

---

## 📄 License

MIT License — maintained by **Fadhil Ikhsan**.
