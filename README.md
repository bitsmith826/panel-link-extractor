# Telegram Panel Link Extractor

Telegram Scraper & Listener berbasis **Python (Telethon)** untuk mengekstrak link panel secara otomatis dari channel / grup Telegram (seperti **FirexPanel**, **AnneBellaPanel**, dan **RizzxAura**), termasuk link yang tersembunyi di dalam tag spoiler, blockquote, inline buttons, maupun teks biasa tanpa format.

---

## 🚀 Fitur Utama

- **Multi-Channel Targeted Scraper**:
  - Mengekstrak riwayat pesan dari channel / grup target spesifik.
  - Mendukung grup privat (via link undangan `https://t.me/+...`) maupun channel publik (seperti `@annebellapanel` dan `@RIZZxPANEL`).
  - Target default:
    1. **FirexPanel** (`https://firexpanel.com/...`)
    2. **AnneBellaPanel** (`https://annebellapanel.vercel.app/...`)
    3. **RizzxAura Panel** (`https://rizzxaura.vercel.app/...`)
- **Ekstraksi Cerdas & Mendalam**:
  - Mengambil link dari format teks biasa (*unformatted plaintext*).
  - Mengambil link dari teks tersembunyi (*spoiler formatting* / `MessageEntitySpoiler`).
  - Mengambil link dari *blockquote*, *inline buttons*, dan *hyperlink entities*.
- **Normalisasi URL Otomatis**:
  - Memastikan seluruh link diawali dengan protokol `https://`.
  - Menghapus prefix `www.` jika ada.
  - Memfilter dan membuang link kosong / beranda (hanya mengambil link dengan path / parameter aktif).
- **Validasi Anti-Duplikat Ketat (Deduplikasi)**:
  - Link yang sudah ada di file output tidak akan pernah dimasukkan ulang.
  - Output diurutkan secara alfabetis (A-Z) setiap kali disimpan.
- **Web Panel Generator**:
  - Mengonversi data database Firebase RTDB dan Auth Key menjadi URL Web Panel siap klik.
  - Mendukung domain **FirexPanel**, **AnneBellaPanel**, dan **RizzxAura**.
  - Mendukung format **Single Panel (`?s=`)** maupun **Multi Panel (`?m=`)**.
  - Dapat langsung membaca file script (seperti `arxpays jio.py`), input manual, atau paste teks.
  - Opsi sinkronisasi otomatis ke koleksi `extracted_links.txt` dan `extracted_links.json`.
- **Autonomous Web Hunter (100% Tanpa Login / Full Auto-Pilot)**:
  - Berburu link web panel secara otomatis dari web preview publik Telegram (`https://t.me/s/...`) tanpa memerlukan akun, nomor HP, atau login session.
  - **Auto-Discovery Channel**: Secara mandiri mendeteksi dan memperluas channel pantauan baru dari pesan *forwarded* dan *mentions*.
  - **Firebase Health Validator Built-in**: Langsung menguji kesehatan database Firebase (ACTIVE / PROTECTED).
  - **Auto-Sync 3 Proyek**: Menyelaraskan link aktif baru ke `panel-link-extractor`, `duolingo-airtel-firebase-panel` (`panels.mjs`), dan `gemini-jio` (`panels.txt`) secara serentak tanpa duplikasi.
- **Scrapling & REA Stealth Hunter (Reverse Engineering & Undetectable Scraping)**:
  - Didukung oleh **[Scrapling](https://github.com/D4Vinci/Scrapling)** dan penyamaran TLS fingerprint (`curl_cffi` modern browser impersonation) untuk memintas anti-bot, rate limiting 429, dan Cloudflare Turnstile.
  - **REA Frontend Bundle Inspector**: Membedah asset JavaScript terkompilasi dari web panel (`firexpanel.com/assets/*.js`, `annebellapanel`, `rizzxaura`) untuk membongkar channel rahasia, join-gates, dan fallback endpoints.
  - **Auto RTDB Synthesis**: Mendeteksi link raw Firebase RTDB (`*.firebaseio.com`) dan secara otomatis menyusunnya menjadi link panel base64 valid (`https://firexpanel.com/?s=...`).
- **Keamanan Akun Berlapis (Anti-Ban & Anti-Flood)**:
  - Penyamaran identitas resmi Telegram Desktop Windows 10.
  - Pacing / jeda aman saat memindai pesan untuk menghindari pembatasan Telegram.
  - Pencadangan sesi otomatis dalam bentuk file `.session` dan portable `StringSession`.

---

## 📋 Persyaratan

- **Python 3.8+**
- **Kredensial Telegram API** (`API_ID` & `API_HASH` dari [my.telegram.org](https://my.telegram.org) - hanya untuk opsi 1, 2, 3).
- **Opsi 6 & 7 (Web Hunter & Scrapling Stealth)**: 100% Bebas Login / Zero Credentials!

---

## 🛠️ Langkah Instalasi

1. **Clone repository ini**:
   ```bash
   git clone https://github.com/bitsmith826/panel-link-extractor.git
   cd panel-link-extractor
   ```

2. **Buat dan aktifkan Virtual Environment**:
   ```powershell
   python -m venv venv
   .\venv\Scripts\activate
   ```

3. **Install dependensi**:
   ```bash
   pip install -r requirements.txt
   pip install scrapling[fetchers] curl_cffi
   ```

4. **Konfigurasi file `.env`** *(Opsional - hanya jika menggunakan mode login)*:
   Salin `.env.example` menjadi `.env`:
   ```bash
   copy .env.example .env
   ```
   Buka file `.env` lalu masukkan `API_ID` dan `API_HASH` Anda.

---

## 💻 Cara Menjalankan

### 1. Mode Interaktif (TUI Menu)
Jalankan script cukup dengan perintah sederhana (otomatis mendeteksi venv):
```powershell
python main.py
```
*(atau `python run.py` / klik dua kali file `start.bat` di Windows)*

#### Menu Utama:
```text
PILIH MENU UTAMA:
  1. Ekstrak Riwayat Pesan Telegram (Scraper Pesan Lama)
  2. Live Listener Telegram (Monitoring Pesan Baru Secara Real-Time)
  3. Mode Hybrid (Scrape Riwayat Dulu + Lanjut Live Listener)
  4. Buat / Generate Link Web Panel (dari File DB/Key atau Manual)
  5. Validasi & Cek Status Panel / Database (Health Checker)
  6. Autonomous Web Hunter (100% Tanpa Login Telegram / Full Auto-Pilot)
  7. Scrapling & REA Stealth Hunter (Reverse Engineering & Full Web Discovery)
  8. Paste & Code Drop Hunter (Pastebin, Rentry, GitHub Gists & Telegra.ph)
  0. Keluar
```

- **Menu 1 (Scraper Riwayat Pesan)**:
  - Memindai riwayat pesan lama dari channel / grup target spesifik atau semua target sekaligus.
- **Menu 2 (Live Listener Real-Time)**:
  - Memantau channel Telegram secara langsung (background daemon). Setiap ada pesan baru berisi panel, link akan otomatis diekstrak, diduplikasi, dan disimpan seketika.
- **Menu 3 (Mode Hybrid)**:
  - Memindai riwayat pesan lama terlebih dahulu, lalu otomatis beralih ke Live Listener agar tidak ada pesan baru yang terlewat.
- **Menu 4 (Web Panel Generator)**:
  - Mengonversi data database Firebase RTDB & Auth Key menjadi link web panel (`?s=` atau `?m=`).
- **Menu 5 (Panel & Firebase Health Validator)**:
  - Menguji keaktifan endpoint database Firebase pada link panel yang tersimpan (Active, Protected, atau Dead) dan menyimpan panel yang aktif ke `active_panels.txt`.
- **Menu 6 (Autonomous Web Hunter - Zero Login)**:
  - Memindai riwayat web publik `t.me/s/` terus-menerus tanpa sesi login Telegram, mengekstrak link panel, memvalidasi kesehatan Firebase, memperluas channel baru (Auto-Discovery), dan menyinkronkan link aktif langsung ke 3 proyek secara serentak.
- **Menu 7 (Scrapling & REA Stealth Hunter)**:
  - Menyamar dengan TLS impersonation Scrapling, membedah aset JavaScript panel web terenkripsi (XOR cracking zxkaiz), merayapi media sosial/YouTube publik, serta memvalidasi & menyelaraskan database aktif.
- **Menu 8 (Paste & Code Drop Hunter)**:
  - Berburu tautan kode dan dump kredensial dari situs paste publik (Pastebin, Rentry, GitHub Gist, Telegra.ph) via Yahoo Dorks, mendekode format raw, dan mengekstrak konfigurasi Firebase RTDB (`databaseURL`, `FIREBASE_URL`).

---

### 2. Mode Headless / 24/7 Background Daemon
Script mendukung eksekusi baris perintah (`CLI flags`) serta script launcher mandiri untuk berjalan 24/7 tanpa henti:

```powershell
# 1. Jalankan Daemon 24/7 Otomatis dengan Auto-Restart Guard (Windows):
.\start_daemon.bat

# 2. Jalankan Autonomous Hunter via CLI:
.\venv\Scripts\python main.py --mode auto-hunter --interval 60

# 3. Jalankan pemindaian satu kali siklus (single scan):
.\venv\Scripts\python main.py --mode auto-hunter --once

# 4. Kustomisasi Dual-Tier (Fast scan 2 halaman, Deep crawl 20 halaman setiap 360 siklus):
.\venv\Scripts\python auto_hunter.py --interval 60 --fast-pages 2 --deep-pages 20 --deep-interval 360

# Monitoring Status Real-Time:
# - Heartbeat status daemon: hunter_status.json
# - Log rotasi detil: hunter.log
```

# 5. Jalankan Scrapling & REA Hunter (Web + Telegram + YouTube):
.\venv\Scripts\python main.py --mode scrapling-hunter

# 6. Jalankan Paste & Code Drop Hunter (Pastebin, Rentry, Gist, Telegra.ph):
.\venv\Scripts\python main.py --mode paste-hunter

# Jalankan validasi kesehatan 10 panel pertama
.\venv\Scripts\python main.py --mode validate --limit 10

# Jalankan ekstraksi riwayat channel RizzxAura (maksimal 50 pesan)
.\venv\Scripts\python main.py --mode scrape --target rizzx --limit 50

# Jalankan Live Listener untuk semua channel di background
.\venv\Scripts\python main.py --mode listen --target all

# Mode Hybrid: scrape history lalu dengarkan pesan baru
.\venv\Scripts\python main.py --mode hybrid --target all
```

---

### 🧪 Menjalankan Automated Unit Tests
Repository ini dilengkapi dengan unit test otomatis mencakup ekstraksi regex, encoding/decoding panel, validasi Firebase, dan integritas penyimpanan:
```powershell
.\venv\Scripts\python -m unittest discover tests -v
```


---

## 📁 Format Output

### 1. `extracted_links.txt`
Format bersih **1 link per baris** (terurut rapi A-Z):
```text
https://annebellapanel.vercel.app/?s=<base64_payload>
https://firexpanel.com/?s=<base64_payload>
https://rizzxaura.vercel.app/?m=<base64_payload>
```

### 2. `extracted_links.json`
Menyimpan riwayat lengkap beserta metadata pesan (ID pesan, tanggal, nama grup, dan potongan teks):
```json
[
  {
    "url": "https://firexpanel.com/?s=<base64_payload>",
    "chat_id": -1002345678901,
    "chat_title": "Example Channel",
    "message_id": 142,
    "timestamp": "2026-10-01 10:35:12",
    "snippet": "https://firexpanel.com/?s=..."
  }
]
```

---

## 🔒 Keamanan & Kerahasiaan Sesi
File sesi Telegram (`.session`), cadangan sesi (`session_backup.txt`, `backups/`), dan data `.env` **sudah otomatis diabaikan di `.gitignore`** sehingga aman dari kebocoran saat di-push ke GitHub.
