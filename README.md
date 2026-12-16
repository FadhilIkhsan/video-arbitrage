[![CI — Lint & Test](https://github.com/FadhilIkhsan/video-arbitrage/actions/workflows/ci.yml/badge.svg)](https://github.com/FadhilIkhsan/video-arbitrage/actions/workflows/ci.yml)
![Release v1.3.0](https://img.shields.io/badge/release-v1.3.0-purple.svg)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)
![Zero Runtime Deps](https://img.shields.io/badge/runtime%20dependencies-zero-brightgreen.svg)
![Platform WSL2 Ubuntu](https://img.shields.io/badge/platform-Ubuntu%20%2F%20WSL2-orange.svg)

# video-arbitrage

**`video-arbitrage`** adalah utilitas CLI (*Command-Line Interface*) berbasis **Python 3.12 + FFmpeg** untuk mengonversi, memotong (*keyframe-aware splitting*), memverifikasi integritas, dan mengukur performa komputasi file video secara deterministik dari direktori mana saja di terminal Ubuntu / WSL2.

Dirancang dengan tiga pilar rekayasa utama: **Smart Remux (Lossless-First)** untuk kecepatan ekstrem tanpa penurunan kualitas, **Telegram Premium Auto-Split (`< 4 GB`)** agar setiap potongan video tetap bisa langsung diputar (*playable*) di Telegram, serta **6-Subsystem Process-Isolated Benchmark** untuk membaca beban riil CPU, RAM, Disk SSD, GPU, NPU, dan konsumsi daya.

---

## 📊 Real-World Benchmark (`v1.2.0` Verified Run)

Pengujian langsung pada batch **43 file `.ts` → `.mp4`** (total durasi media **9 jam 18 menit 20,2 detik**, mencakup file pendek `58,4s` hingga hampir 1 jam `3.563,3s` serta *edge case* video tanpa trek audio `h264/no-audio`) pada **Acer Swift Go 14 AI — Intel Core Ultra 5 125H, 32 GB RAM, NVMe Kingston, Windows 11 26H2 (WSL2 Ubuntu 24.04)**:

| Subsistem / Metrik | Hasil Aktual (`video-arbitrage`) | Isolasi & Keterangan Teknis |
| :--- | :--- | :--- |
| **Total File & Keberhasilan** | **43 / 43 Sukses (0 Gagal)** | Seluruh file berspasi, tanda baca, & karakter Unicode lolos verifikasi `ffprobe`. |
| **Mode Eksekusi** | **43 / 43 `[REMUX]`** | Bitstream H.264/AAC disalin utuh (`-c copy`), tanpa penurunan kualitas visual. |
| **Wall-Clock & Speed** | **`2m 52.4s`** (**`194.4x realtime`**) | Memproses `9h 18m 20.2s` video di bawah 3 menit secara sekuensial. |
| **CPU (Process-Only)** | **`6.10%`** (of 8 WSL cores) / **`48.8%`** (1-core) | `84.18s` CPU time (`user + sys`) khusus `ffmpeg`/`ffprobe` via `RUSAGE_CHILDREN`. |
| **RAM (Process-Only)** | **`81.3 MB` Peak RSS** | Diukur khusus proses anak `ffmpeg`/`ffprobe` dari alokasi `9.71 GB` WSL2. |
| **Disk SSD I/O (Process-Only)** | **Read `7,790.23 MB` → Write `7,513.99 MB`** | Throughput **`88.79 MB/s`** melintasi jembatan 9P/DrvFs `/mnt/c/` pada NVMe SSD. |
| **GPU & NPU (Host Snapshot)** | **Intel Arc `0.4%`** \| **Intel AI Boost `0.0%`** | Remux murni tidak membebani iGPU maupun NPU sehingga suhu laptop tetap rendah. |
| **Keamanan File Asli** | **Tidak Tersentuh** | Seluruh hasil diisolasi di `./converted/` untuk verifikasi *preview* yang aman. |

---

## ✨ Fitur Utama

1. **Smart Remux (Lossless-First):**
   Memindai codec video, audio, dan *pixel format* via `ffprobe`. Jika sudah kompatibel dengan kontainer tujuan (`h264`/`hevc`/`av1` + `aac`/`mp3` + `yuv420p`), `ffmpeg` melakukan *remux* instan (`-c copy -movflags +faststart`) ditambah filter bitstream `-bsf:a aac_adtstoasc` khusus kontainer `.ts`.
2. **Automatic Re-Encode Fallback:**
   Jika codec asal tidak kompatibel, *pixel format* bukan `yuv420p` (penyebab umum layar hitam di Windows preview), atau *remux* gagal akibat bitstream korup, engine otomatis beralih ke *re-encode* universal (`libx264` + `yuv420p` + `aac`).
3. **Keyframe-Aware Video Splitting & Telegram Premium Auto-Split (`v1.3.0`):**
   * Mendukung pemotongan otomatis pasca-konversi (`convert ... --telegram` / `--max-size`) maupun pemotongan langsung file video pilihan (`split <file...>`).
   * Menggunakan *stream-copy* (`-c copy -avoid_negative_ts make_zero -movflags +faststart`) sehingga **setiap part (`_part01.mp4`, `_part02.mp4`, dst.) langsung bisa diputar dan menampilkan *thumbnail* di Telegram** tanpa perlu digabung ulang.
   * Dilengkapi **Adaptive VBR Overshoot Guard** (hingga 3 iterasi koreksi durasi bila lonjakan bitrate membuat ukuran melebihi batas) dan **Zero-Gap Continuity** (titik potong part berikutnya mengikuti durasi aktual hasil `ffprobe` part sebelumnya).
4. **Anti-Crash Post-Verification:**
   Setiap file output (termasuk setiap part hasil `split`) otomatis diverifikasi ulang dengan `ffprobe` untuk memastikan stream video valid dan durasi `> 0` detik.
5. **Isolated Output (`./converted/`):**
   File hasil selalu ditempatkan di subfolder `./converted/` di dalam direktori aktif agar file sumber tetap aman untuk *crosscheck* manual.
6. **6-Subsystem Compute & Hardware Benchmark (`v1.2.0`):**
   Menggabungkan metrik **Process-Only** dari kernel Linux (CPU, RAM Peak RSS, Disk Read/Write/Throughput) dengan **Host Telemetry Snapshot** via Windows Interop (GPU, NPU, Model SSD, Power/Watt), lengkap dengan ekspor `--benchmark-json` dan penanganan `Ctrl+C` (*graceful exit* dengan laporan parsial).
7. **Zero Runtime Dependencies & Scalable Format Registry:**
   Kode produksi hanya memakai *Python Standard Library* + binary `ffmpeg`/`ffprobe` sistem. Profil ekstensi dan codec terpusat di `config.py` untuk ekspansi mudah ke `.ts`, `.mov`, `.mkv`, `.webm`, `.avi`, `.flv`, dan `.m4v`.

---

## 🗂️ Struktur Direktori & Alur Kerja Internal

```text
video-arbitrage/
├── .github/
│   └── workflows/
│       └── ci.yml                  # GitHub Actions CI: install ffmpeg -> Ruff -> YAML -> Pytest
├── src/
│   └── video_arbitrage/
│       ├── __init__.py             # Metadata paket & versi (__version__ = "1.3.0")
│       ├── config.py               # Format Registry, parser ukuran (gb/mb/gib), & batas aman Telegram
│       ├── benchmark.py            # Telemetri 6 subsistem (Linux RUSAGE_CHILDREN + WSL2 Host Interop)
│       ├── engine.py               # FFprobe inspector, Smart Remux, Fallback, Keyframe Split, & Verify
│       └── cli.py                  # Parser subcommand `convert` & `split` + clean Ctrl+C handler
├── tests/
│   └── test_video_arbitrage.py     # 7 automated tests (unit + real ffmpeg TS->MP4 & multi-part split)
├── Makefile                        # Shortcut kualitas lokal: make check, make lint, make test
├── requirements-dev.txt            # Dependensi pengembangan saja (pytest, ruff, pyyaml)
├── .gitignore                      # Blokir .venv/, cache, converted/, dan file video mentah
└── README.md                       # Dokumentasi utama repositori
```

### Alur Eksekusi Internal (`engine.py` + `benchmark.py`)
```text
Input File (.ts / .mov / .mp4 / ...)
   │
   ├──[Subcommand: split]───────────────────────────────────────────────┐
   │                                                                    ▼
   └──[Subcommand: convert]                                  [S1] Cek Ukuran vs max_bytes
          │                                                       │
          ▼                                                       ├── <= batas? -> SKIPPED
   [1] ffprobe Inspector (codec + pix_fmt + durasi)               │
          │                                                       └── > batas? -> [S2] Adaptive Keyframe Split
          ├── Kompatibel & yuv420p? ──► [2A] Smart Remux (-c copy)        (-c copy + faststart + VBR guard)
          │                                   │                           │
          │                                   └── Gagal? ──► [2B]         ▼
          └── Tidak Kompatibel / --reencode ──► [2B] Re-Encode       [S3] ffprobe Verify tiap part
                                                     │                    │
                                                     ▼                    ▼
                                       [3] Post-Conversion Verify    ./converted/<stem>_part01.mp4 ...
                                                     │
                                                     ├── > max_bytes? ──► Masuk ke [S2] lalu hapus file temp
                                                     └── <= max_bytes ──► ./converted/<stem>.mp4
                                                                              │
                                                                              ▼
                                                          [4] 6-Subsystem Benchmark Report (+ optional JSON)
```

---

## 📋 Requirements

### Runtime (Wajib untuk Pemakaian Harian)
* **OS:** Ubuntu 22.04 / 24.04 LTS (Native Linux atau Windows 11 WSL2)
* **Python:** `3.12+`
* **FFmpeg Suite:** `ffmpeg` dan `ffprobe` terpasang di sistem (`sudo apt install -y ffmpeg`)

### Development (Opsional untuk Testing & CI)
* `pytest>=9.0.0` (Automated Testing)
* `ruff>=0.17.0` (Linter & Formatter)
* `pyyaml>=6.0.0` (Validasi sintaks YAML GitHub Actions)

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
Agar perintah `video-arbitrage` bisa dipanggil langsung dari direktori mana pun (termasuk folder Windows `/mnt/c/Users/...`):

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

Pastikan `~/scripts` terdaftar di `$PATH` (`~/.zshrc` atau `~/.bashrc`), lalu reload shell:
```zsh
export PATH="$HOME/scripts:$PATH"
source ~/.zshrc && rehash
which video-arbitrage
```

---

## 🚀 Cara Penggunaan (Dari Direktori Mana Saja)

`video-arbitrage` memiliki 2 subcommand utama: **`convert`** (konversi format + opsional auto-split) dan **`split`** (potong langsung file video pilihan tanpa konversi ulang).

### A. Konversi Video (`convert`)
```zsh
# 1. Konversi SEMUA file .ts di folder aktif ke ./converted/*.mp4
video-arbitrage convert ts to mp4 --all

# 2. Konversi SEMUA format video yang didukung (.ts, .mov, .mkv, dll.) ke ./converted/*.mp4
video-arbitrage convert all to mp4 --all

# 3. Konversi 1 file spesifik (bungkus tanda kutip jika nama file berspasi)
video-arbitrage convert "recording 01.ts" to mp4

# 4. Konversi + Auto-Split otomatis untuk Telegram Premium (batas aman 3.90 GB per part)
video-arbitrage convert "video_9gb.ts" to mp4 --telegram

# 5. Konversi + Auto-Split dengan batas ukuran kustom (mendukung kb, mb, gb, kib, mib, gib)
video-arbitrage convert "video_9gb.ts" to mp4 --max-size 4gb

# 6. Paksa re-encode jika ada file bandel gagal preview di Windows + timpa output lama
video-arbitrage convert "recording 01.ts" to mp4 --reencode --crf 20 -f
```

### B. Potong Langsung Video Pilihan (`split`) — Tanpa Konversi Ulang
Cocok untuk file `.mp4` (atau format lain) yang sudah jadi tetapi ukurannya melebihi batas unggah **4 GB Telegram Premium**:

```zsh
# 1. Potong 1 video besar memakai batas aman default Telegram Premium (3.90 GB)
video-arbitrage split "film_9gb.mp4" --telegram

# 2. Potong beberapa video pilihan sekaligus dengan batas tepat 4 GB desimal (4,000,000,000 B)
video-arbitrage split "clip_A_4.08gb.mp4" "clip_B_9gb.mp4" --max-size 4gb

# 3. Uji coba cepat dengan batas ukuran kecil (misal 500 MB) ke folder kustom
video-arbitrage split "sample.mp4" --max-size 500mb -o ./parts_test -f

# 4. Buka folder hasil langsung di Windows Explorer untuk cek preview tiap part
explorer.exe converted
```

### Panduan Margin Ukuran Telegram Premium (`GB` vs `GiB`)

| Opsi Flag | Batas Byte Eksak | Setara di Windows (`GiB`) | Status vs Plafon Telegram Premium (`4.000 MiB` = `4,194 GB`) |
| :--- | :---: | :---: | :--- |
| **`--telegram`** *(Rekomendasi)* | `3.900.000.000 B` | `3,63 GiB` | Aman (`~294 MB` buffer terhadap *overhead* header MP4). |
| **`--max-size 4gb`** | `4.000.000.000 B` | `3,73 GiB` | Aman (`~194 MB` buffer di bawah `4.000 MiB`). |
| **`--max-size 4gib`** | `4.294.967.296 B` | `4,00 GiB` | **Melebihi plafon Telegram** (`4.096 MiB > 4.000 MiB`) — hindari untuk upload Telegram. |

### Referensi Lengkap Flag & Opsi

| Flag / Argumen | Subcommand | Default | Fungsi |
| :--- | :---: | :--- | :--- |
| `<source> to <target>` | `convert` | *(Wajib)* | Format asal (`ts`, `mov`, `mkv`, `all`) atau path file → format tujuan (`mp4`, `mov`, `mkv`). |
| `<files...>` | `split` | *(Wajib)* | 1 atau lebih path file video yang ingin dipotong. |
| `--all` | `convert` | `False` | Memindai & mengonversi seluruh file cocok di direktori aktif. |
| `--telegram` | `convert`, `split` | `False` | Mengaktifkan batas aman Telegram Premium **`3.90 GB`** untuk pemotongan otomatis. |
| `--max-size <str>` | `convert`, `split` | `None` / `3.9gb` | Batas kustom per part (contoh: `4gb`, `3.9gb`, `500mb`, `3900mib`). |
| `-o, --out-dir` | `convert`, `split` | `./converted` | Direktori tujuan hasil konversi/pemotongan. |
| `-f, --force` | `convert`, `split` | `False` | Menimpa file output/part lama yang sudah ada (default: `SKIPPED`). |
| `--reencode` | `convert` | `False` | Mengabaikan Smart Remux dan memaksa *re-encode* (`libx264` + `yuv420p` + `aac`). |
| `--crf <int>` | `convert` | `20` | Kualitas video saat *re-encode* (rentang umum `18–24`; makin kecil = makin tajam). |
| `--benchmark-json <path>` | `convert`, `split` | `None` | Menyimpan laporan benchmark 6 subsistem ke file JSON terstruktur. |
| `--no-benchmark` | `convert`, `split` | `False` | Menyembunyikan ringkasan benchmark di akhir eksekusi terminal. |

---

## ⏱️ 6-Subsystem Compute & Hardware Benchmark (`v1.2.0`)

Setiap eksekusi `convert` maupun `split` secara otomatis memisahkan pengukuran antara **beban murni proses tool** (bebas kontaminasi browser/aplikasi Windows lain) dan **snapshot sensor perangkat keras host**:

* **Process-Only (Kernel Linux `RUSAGE_CHILDREN`):** CPU Time (`user + sys`), rata-rata utilisasi CPU (`1-core equiv %` dan `% of all WSL logical cores`), Peak RAM `ffmpeg`/`ffprobe` (`Peak RSS MB`), serta Disk Read/Write MB dan I/O Throughput (`MB/s`).
* **Host Telemetry Snapshot (WSL2 Windows Interop):** Model CPU, GPU (`Win32_VideoController` + GPU Engine `%`), NPU (`Intel AI Boost` / PnP), Model NVMe SSD, serta status sumber daya & Watt baterai (`BatteryStatus.DischargeRate` + estimasi energi `Wh`).
* **Graceful Interrupt (`Ctrl+C`):** Menekan `Ctrl+C` di tengah batch panjang langsung menghentikan eksekusi secara bersih (exit code `130`) tanpa *traceback* Python dan tetap mencetak laporan benchmark parsial dari file yang sudah selesai.

```zsh
# Jalankan konversi/split + simpan laporan telemetri lengkap ke JSON
video-arbitrage convert ts to mp4 --all --benchmark-json acer_benchmark.json
```

---

## 🖱️ Integrasi Klik Kanan Windows Explorer → Ubuntu Zsh

Agar lo bisa klik kanan folder video mana pun di Windows Explorer → pilih **Open in Terminal** → langsung jalankan perintah di folder tersebut:

1. Buka **Windows Terminal** → tekan **`Ctrl + ,`** (Settings).
2. **Startup → Default profile:** Pilih **`Ubuntu-24.04`**.
3. **Profiles → `Ubuntu-24.04` → Starting directory:**
   * Centang **`Use parent process directory`** (jangan mengisi teks path manual di kolom tersebut).
4. Klik **Save**.

---

## 🧪 Development, Testing, & CI/CD

Sebelum melakukan `git push` atau rilis tag baru, selalu jalankan gerbang kualitas lokal:

```zsh
make check      # Menjalankan Ruff linter + Validasi YAML + 7 Pytest (real ffmpeg convert & split)
make lint-fix   # Auto-fix error gaya kode / urutan import via Ruff
make clean      # Bersihkan cache __pycache__, .pytest_cache, .ruff_cache
```

Setiap *push* atau *Pull Request* ke branch `main` otomatis diverifikasi oleh **GitHub Actions** (`.github/workflows/ci.yml`) yang menginstal `ffmpeg`, menjalankan `ruff check .`, dan mengeksekusi seluruh *test suite* (`PYTHONPATH=src python -m pytest -v`) pada runner `ubuntu-latest`.

---

## 🛡️ Troubleshooting

| Masalah | Penyebab | Solusi |
| :--- | :--- | :--- |
| `zsh: command not found: video-arbitrage` | `~/scripts` belum masuk `$PATH` atau hash Zsh belum di-refresh. | Pastikan `export PATH="$HOME/scripts:$PATH"` ada di `~/.zshrc`, lalu jalankan `source ~/.zshrc && rehash`. |
| Upload ke Telegram Premium ditolak meski sudah di-split | Memakai `--max-size 4gib` (`4.096 MiB`) yang melewati batas `4.000 MiB` Telegram. | Gunakan `--telegram` (`3.90 GB`) atau `--max-size 4gb` (`3.815 MiB`). |
| File `.mp4` hasil remux tidak muncul preview / layar hitam | Codec atau *pixel format* asal tidak didukung player bawaan Windows. | Jalankan ulang file tersebut dengan `--reencode -f` (otomatis memaksa `libx264` + `yuv420p`). |
| Power Usage hanya tampil `AC Power (Plugged In)` tanpa angka Watt | Sensor WMI `BatteryStatus.DischargeRate` di banyak laptop Windows hanya aktif saat mode baterai. | Perilaku normal; uji di mode baterai (*unplugged*) bila ingin membaca angka Watt & estimasi `Wh`. |
| `chdir(...) failed 2` saat buka Windows Terminal | Kolom *Starting directory* terisi teks path yang tidak valid. | Centang **`Use parent process directory`** dan kosongkan kolom path manual. |
| Nama file berspasi / simbol error di Zsh | Argumen tidak dibungkus tanda kutip. | Bungkus nama file dengan tanda kutip ganda: `"nama file.ts"`. |

---

## 🗺️ Roadmap Pengembangan (Demand-Driven Scale-Up)

- [x] **v1.0.0 — Core Engine & CI:** Smart Remux + Auto-Fallback + `ffprobe` verify + `./converted/` isolation + GitHub Actions CI.
- [x] **v1.1.0 — Built-In Compute Benchmark:** Telemetri wall-clock time, CPU time, speed multiplier, Peak RAM, dan ekspor JSON.
- [x] **v1.2.0 — 6-Subsystem Telemetry & Clean Interrupt:** Isolasi CPU/RAM/Disk process-only + WSL2 host GPU/NPU/SSD/Power snapshot + graceful `Ctrl+C`.
- [x] **v1.3.0 — Telegram Premium Auto-Split (`< 4 GB`):** Subcommand `split`, flag `--telegram` & `--max-size`, adaptive VBR overshoot guard, dan zero-gap keyframe splitting.
- [ ] **v1.4.0 — Modern Packaging (`pyproject.toml` + `uv`):** Migrasi dari wrapper bash manual ke `[project.scripts]` (`uv tool install --editable .`).
- [ ] **v1.5.0 — Parallel Batch Processing & Dry-Run:** Flag `--workers <N>` untuk *re-encode* paralel dan `--dry-run` untuk simulasi rencana eksekusi.
- [ ] **v1.6.0 — Interactive Picker (`fzf`) & Audio Extraction:** Flag `--pick` untuk seleksi file interaktif dan preset ekstraksi audio (`to mp3`/`wav`).
- [ ] **v2.0.0 — Hardware Acceleration (Opsional):** Deteksi otomatis GPU encoder (`h264_nvenc` / `qsv` / `vaapi`) untuk mempercepat batch *re-encode* besar.

---

## 📄 License

MIT License — maintained by **Fadhil Ikhsan**.
