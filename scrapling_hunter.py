import os
import re
import sys
import json
import time
import base64
import asyncio
import subprocess
import urllib.parse
from datetime import datetime
from typing import List, Set, Dict, Any, Optional

# Auto-redirect ke venv jika dijalankan via python sistem biasa
_current_dir = os.path.dirname(os.path.abspath(__file__))
_venv_python = os.path.join(_current_dir, "venv", "Scripts", "python.exe")
if os.path.exists(_venv_python) and sys.executable.lower() != _venv_python.lower():
    try:
        sys.exit(subprocess.run([_venv_python, os.path.abspath(__file__)] + sys.argv[1:]).returncode)
    except KeyboardInterrupt:
        sys.exit(0)

# Import Scrapling
try:
    from scrapling import Fetcher
    SCRAPLING_AVAILABLE = True
except ImportError:
    SCRAPLING_AVAILABLE = False
    import urllib.request
    import urllib.error

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich import box

import config
import storage
from extractor import clean_url, normalize_panel_url
import panel_validator

# Konfigurasi encoding konsol Windows agar karakter unicode/emoji tampil normal
if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

console = Console()

MONITORED_CHANNELS_FILE = "monitored_channels.json"
DUOLINGO_MJS_PATH = os.environ.get("DUOLINGO_MJS_PATH", os.path.abspath(os.path.join(_current_dir, "..", "duolingo-airtel-firebase-panel", "panels.mjs")))
GEMINI_JIO_TXT_PATH = os.environ.get("GEMINI_JIO_TXT_PATH", os.path.abspath(os.path.join(_current_dir, "..", "gemini-jio", "panels.txt")))

KNOWN_PANEL_ROOTS = [
    "https://firexpanel.com/",
    "https://annebellapanel.vercel.app/",
    "https://rizzxaura.vercel.app/",
    "https://zxkaiz.vercel.app/"
]

MONITORED_YOUTUBE_CHANNELS = [
    "https://www.youtube.com/@VICKY_is_LIVE_M4_vala"
]

ZXKAI_XOR_KEY = b"ZXKAIv1_Xk9mP2wN7qL4vR6jH3cF8yT1ZbE5sA09"

DEFAULT_PASTE_DORKS = [
    'site:pastebin.com "firebaseio.com"',
    'site:rentry.co "firebaseio.com"',
    'site:rentry.co "firexpanel"',
    'site:gist.github.com "firebaseio.com"',
    'site:telegra.ph "firexpanel"',
    'site:telegra.ph "firebaseio.com"',
    'site:github.com "firexpanel"',
    'site:github.com "firebase-panel"'
]

def convert_to_raw_url(url: str) -> str:
    """Mengonversi URL halaman pastebin/rentry/gist menjadi URL raw text konten murni."""
    # Pastebin: https://pastebin.com/xyz -> https://pastebin.com/raw/xyz
    m_pb = re.match(r'https?://(?:www\.)?pastebin\.com/([a-zA-Z0-9]+)$', url)
    if m_pb and m_pb.group(1).lower() not in ("raw", "login", "signup", "pro", "tools", "languages"):
        return f"https://pastebin.com/raw/{m_pb.group(1)}"

    # Rentry: https://rentry.co/xyz -> https://rentry.co/xyz/raw
    m_rentry = re.match(r'https?://(?:www\.)?rentry\.co/([a-zA-Z0-9_-]+)(?:/edit)?$', url)
    if m_rentry and m_rentry.group(1).lower() not in ("what", "how", "raw", "edit"):
        return f"https://rentry.co/{m_rentry.group(1)}/raw"

    # GitHub Gist: https://gist.github.com/user/id -> https://gist.githubusercontent.com/user/id/raw
    m_gist = re.match(r'https?://gist\.github\.com/([a-zA-Z0-9_-]+)/([a-f0-9]+)', url)
    if m_gist:
        return f"https://gist.githubusercontent.com/{m_gist.group(1)}/{m_gist.group(2)}/raw"

    return url

def load_monitored_channels() -> List[str]:
    """Memuat daftar channel Telegram publik yang dipantau."""
    if os.path.exists(MONITORED_CHANNELS_FILE):
        try:
            with open(MONITORED_CHANNELS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return sorted(list(set(c.strip().lstrip("@") for c in data if c.strip())))
        except Exception:
            pass
    return ["annebellapanel", "RIZZxPANEL", "firexpanel", "pannellooters"]

def save_monitored_channels(channels: List[str]):
    """Menyimpan daftar channel yang dipantau dengan deduplikasi & pengurutan rapi."""
    cleaned = sorted(list(set(c.strip().lstrip("@") for c in channels if c.strip())))
    with open(MONITORED_CHANNELS_FILE, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, indent=2)

def fetch_stealth_html(url: str, timeout: float = 10.0) -> Optional[str]:
    """
    Mengambil konten HTML secara stealth menggunakan Scrapling Fetcher (curl_cffi TLS impersonation).
    Fallback otomatis ke urllib standar jika Scrapling tidak tersedia.
    """
    if SCRAPLING_AVAILABLE:
        try:
            resp = Fetcher.get(url, timeout=timeout)
            if resp.status == 200:
                if hasattr(resp, "body"):
                    return resp.body.decode("utf-8", errors="ignore")
                elif hasattr(resp, "text"):
                    return resp.text
            elif resp.status == 404:
                return None
        except Exception:
            pass

    # Fallback urllib
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Referer": "https://www.google.com/"
    }
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return None
    return None

def encode_single_url_to_panel(db_url: str) -> str:
    """Mengonversi raw Firebase RTDB URL menjadi link panel Firex valid berbasis base64."""
    clean = db_url.strip().rstrip("/")
    raw = f"{clean}|||{clean}"
    b64 = base64.b64encode(raw.encode("utf-8")).decode("utf-8")
    return f"https://firexpanel.com/?s={b64}"

def decode_zxkai_token(token: str) -> Optional[str]:
    """Mendekripsi token XOR dari panel zxkaiz dan mengembalikan db_url jika ada."""
    try:
        b64 = token.replace("-", "+").replace("_", "/")
        padded = b64 + "=" * ((4 - len(b64) % 4) % 4)
        bin_data = base64.b64decode(padded)
        dec = bytearray(len(bin_data))
        for i in range(len(bin_data)):
            dec[i] = bin_data[i] ^ ZXKAI_XOR_KEY[i % len(ZXKAI_XOR_KEY)]
        obj = json.loads(dec.decode("utf-8"))
        if isinstance(obj, dict) and "u" in obj:
            return obj["u"]
    except Exception:
        pass
    return None

def extract_panels_and_firebases(html: str) -> Set[str]:
    """
    Mengekstrak seluruh tautan panel web (firexpanel, annebellapanel, rizzxaura, zxkaiz),
    mendekode XOR token zxkaiz, dan mendeteksi link raw Firebase RTDB untuk disintesis.
    """
    results: Set[str] = set()

    # 1. Tautan panel web eksisting (Firex, AnneBella, RizzxAura)
    panel_pattern = re.compile(
        r'https?://(?:firexpanel\.com|annebellapanel\.vercel\.app|rizzxaura\.vercel\.app)[^\s<>"\'`\(\)\[\]\{\}]+',
        re.IGNORECASE
    )
    for m in panel_pattern.findall(html):
        norm = normalize_panel_url(m)
        if norm and ("?s=" in norm or "?m=" in norm):
            results.add(norm)

    # 2. Tautan panel zxkaiz (XOR encrypted)
    zxkai_pattern = re.compile(
        r'https?://zxkaiz\.vercel\.app/[^\s<>"\'`\(\)\[\]\{\}]+',
        re.IGNORECASE
    )
    for m in zxkai_pattern.findall(html):
        match_s = re.search(r'[?&]s=([^&#\s]+)', m)
        if match_s:
            token = match_s.group(1)
            db_url = decode_zxkai_token(token)
            if db_url:
                synth = encode_single_url_to_panel(db_url)
                results.add(synth)

    # 3. Tautan raw Firebase RTDB yang dibagikan langsung di chat/halaman (termasuk regional domain)
    rtdb_pattern = re.compile(
        r'https?://[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*\.(?:firebaseio\.com|firebasedatabase\.app)',
        re.IGNORECASE
    )
    for fb in rtdb_pattern.findall(html):
        if "your-project" not in fb and "project1" not in fb:
            synth = encode_single_url_to_panel(fb)
            results.add(synth)

    # 4. Deteksi konfigurasi variabel kode (databaseURL, FIREBASE_URL, DB_URL, dll.)
    var_pattern = re.compile(
        r'(?:databaseURL|FIREBASE_URL|DB_URL|firebase_url)\s*[:=]\s*["\'](https?://[a-zA-Z0-9_.-]+\.(?:firebaseio\.com|firebasedatabase\.app))["\']',
        re.IGNORECASE
    )
    for var_url in var_pattern.findall(html):
        synth = encode_single_url_to_panel(var_url)
        results.add(synth)

    return results

def discover_channels_from_html(html: str, existing_channels: Set[str]) -> List[str]:
    """
    Menganalisis mention dan tautan channel t.me di dalam konten HTML.
    Menyaring hanya channel potensial yang berhubungan dengan panel / database.
    """
    discovered: Set[str] = set()
    existing_lower = set(c.lower() for c in existing_channels)
    ignored = {"telegram", "joinchat", "addstickers", "iv", "share", "admin", "bot", "google"}

    # Cari t.me/username (baik di href maupun teks polos)
    tme_links = re.findall(r'(?:href=["\'])?https?://t\.me/([a-zA-Z0-9_]{4,32})', html)
    for ch in tme_links:
        clean = ch.strip().lstrip("@")
        if clean.lower() not in existing_lower and clean.lower() not in ignored:
            if re.search(rf'{clean}.*?(?:panel|firebase|rtdb|free|key|looters)', html, re.IGNORECASE) or "panel" in clean.lower():
                discovered.add(clean)

    # Cari mention @username
    mentions = re.findall(r'@([a-zA-Z0-9_]{4,32})', html)
    for ch in mentions:
        clean = ch.strip()
        if clean.lower() not in existing_lower and clean.lower() not in ignored:
            if any(k in clean.lower() for k in ("panel", "rtdb", "aura", "looters")):
                discovered.add(clean)

    return sorted(list(discovered))

async def reverse_engineer_panel_frontends() -> Dict[str, Any]:
    """
    REA (Reverse Engineering Analysis):
    Mengambil file HTML dan asset JavaScript bundle dari panel web (firexpanel, annebellapanel, rizzxaura).
    Membedah script frontend untuk menemukan channel Telegram join-gate, hardcoded backend endpoint,
    atau link cadangan yang disematkan oleh pembuat panel.
    """
    loop = asyncio.get_running_loop()
    discovered_channels: Set[str] = set()
    discovered_endpoints: Set[str] = set()

    for root_url in KNOWN_PANEL_ROOTS:
        html = await loop.run_in_executor(None, fetch_stealth_html, root_url)
        if not html:
            continue

        # Cari link t.me langsung di HTML
        tme_matches = set(re.findall(r't\.me/([a-zA-Z0-9_]{4,32})', html))
        for t in tme_matches:
            if t.lower() not in ("telegram", "joinchat", "share", "addstickers"):
                discovered_channels.add(t)

        # Cari referensi JS bundles (misal /assets/index-FPfix2025.js)
        js_scripts = re.findall(r'src=["\'](/assets/[^"\']+\.js)["\']', html)
        for js_rel in js_scripts:
            full_js_url = root_url.rstrip("/") + js_rel
            js_code = await loop.run_in_executor(None, fetch_stealth_html, full_js_url)
            if js_code:
                # Cari mention channel di dalam JS bundle terkompilasi
                js_tmes = set(re.findall(r't\.me/([a-zA-Z0-9_]{4,32})', js_code))
                for t in js_tmes:
                    if t.lower() not in ("telegram", "joinchat", "share", "rollup"):
                        discovered_channels.add(t)

                # Cari firebase RTDB hardcoded
                js_firebases = set(re.findall(r'https?://[a-zA-Z0-9_-]+\.(?:firebaseio\.com|firebasedatabase\.app)', js_code))
                for fb in js_firebases:
                    if "your-project" not in fb and "project1" not in fb:
                        discovered_endpoints.add(fb)

    # Tambahkan channel baru yang ditemukan ke daftar pantauan
    current_channels = load_monitored_channels()
    new_channels = [c for c in discovered_channels if c.lower() not in set(x.lower() for x in current_channels)]
    if new_channels:
        updated = sorted(list(set(current_channels + new_channels)))
        save_monitored_channels(updated)

    return {
        "new_channels": new_channels,
        "discovered_endpoints": sorted(list(discovered_endpoints))
    }

async def sync_all_three_projects(new_active_panels: List[str]) -> Dict[str, Any]:
    """
    Sinkronisasi cross-project yang sempurna:
    1. Menyimpan ke extracted_links.txt & extracted_links.json (panel-link-extractor)
    2. Menyimpan ke duolingo-airtel-firebase-panel/panels.mjs (dengan update counter // Total: X panels)
    3. Menyimpan ke gemini-jio/panels.txt
    Seluruh file diurutkan secara alfabetis (A-Z) dengan nol duplikasi!
    """
    if not new_active_panels:
        return {"total": len(storage.load_existing_urls()), "added": 0}

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 1. Simpan ke local storage
    entries = []
    for p in new_active_panels:
        entries.append({
            "url": p,
            "chat_id": 0,
            "chat_title": "Scrapling Stealth Hunter",
            "message_id": 0,
            "timestamp": now_str,
            "snippet": "Discovered & verified via Scrapling Stealth REA Engine"
        })
    await storage.save_extracted_links(entries)

    # Ambil seluruh dataset yang sudah diperbarui & urutkan alfabetis
    all_urls = sorted(list(storage.load_existing_urls()))
    total_count = len(all_urls)

    # Tulis ulang extracted_links.txt agar 100% rapi berurutan A-Z
    with open(config.OUTPUT_FILE_TXT, "w", encoding="utf-8") as f:
        f.write("\n".join(all_urls) + "\n")

    # 2. Sinkronisasi ke duolingo (panels.mjs)
    if os.path.exists(DUOLINGO_MJS_PATH):
        try:
            mjs_lines = [
                "// Auto-generated & verified active panels list",
                f"// Total: {total_count} panels",
                "export const FIREBASE_PANELS = ["
            ]
            for u in all_urls:
                mjs_lines.append(f'  "{u}",')
            mjs_lines.append("];")
            mjs_lines.append("")
            mjs_lines.append("// Alias for backwards compatibility")
            mjs_lines.append("export const PANEL_URLS = FIREBASE_PANELS;")
            mjs_lines.append("")
            with open(DUOLINGO_MJS_PATH, "w", encoding="utf-8") as f:
                f.write("\n".join(mjs_lines))
        except Exception as e:
            console.print(f"[dim red]Error sync panels.mjs: {e}[/dim red]")

    # 3. Sinkronisasi ke gemini-jio (panels.txt)
    if os.path.exists(GEMINI_JIO_TXT_PATH):
        try:
            with open(GEMINI_JIO_TXT_PATH, "w", encoding="utf-8") as f:
                f.write("\n".join(all_urls) + "\n")
        except Exception as e:
            console.print(f"[dim red]Error sync gemini-jio: {e}[/dim red]")

    return {"total": total_count, "added": len(new_active_panels)}

async def run_scrapling_hunter(max_pages_per_channel: int = 5, channels_override: Optional[List[str]] = None, include_pastes: bool = True):
    """
    Alur kerja utama Scrapling Stealth REA Hunter:
    1. Reverse engineer frontend web panel untuk mengungkap channel baru.
    2. Deep crawl riwayat publik channel Telegram via Scrapling Fetcher.
    3. Crawl media sosial publik & code drops (Pastebin, Rentry, Gist).
    4. Sintesis panel dari raw database RTDB.
    5. Validasi concurrent kesehatan database (ACTIVE 200).
    6. Auto-sync tri-project.
    """
    console.print(
        Panel(
            "[bold cyan]Scrapling & REA Stealth Hunter[/bold cyan]\n"
            "[dim]Undetectable Web Scraper & Frontend Reverse Engineering Engine\n"
            "Mencari link panel & database Firebase secara otomatis tanpa login Telegram.[/dim]",
            border_style="cyan",
            box=box.ROUNDED
        )
    )

    loop = asyncio.get_running_loop()
    existing_urls = storage.load_existing_urls()
    console.print(f"[dim]Koleksi panel aktif terverifikasi saat ini: [bold green]{len(existing_urls)}[/bold green] panel[/dim]\n")

    # Langkah 1: REA Frontend Bundle Reverse Engineering
    with Progress(SpinnerColumn(), TextColumn("[bold yellow]Membedah asset JavaScript panel web (REA)...[/bold yellow]"), TimeElapsedColumn(), console=console) as progress:
        task = progress.add_task("rea", total=None)
        rea_results = await reverse_engineer_panel_frontends()
        progress.remove_task(task)

    new_ch = rea_results["new_channels"]
    if new_ch:
        console.print(f"[bold green]✓ REA Discovery:[/bold green] Menemukan channel Telegram baru dari asset web: [cyan]{', '.join(f'@{c}' for c in new_ch)}[/cyan]")
    else:
        console.print("[dim]✓ REA Asset Check: Seluruh channel official dari panel web sudah terpantau.[/dim]")

    # Langkah 2: Pindai channel Telegram yang dipantau
    channels = channels_override or load_monitored_channels()
    console.print(f"\n[bold white]Memindai {len(channels)} channel Telegram publik (Maks {max_pages_per_channel} halaman per channel)...[/bold white]")

    all_candidate_panels: Set[str] = set()
    discovered_channels_total: Set[str] = set()

    for idx, channel in enumerate(channels, 1):
        console.print(f"[{idx}/{len(channels)}] Mengakses [bold yellow]@{channel}[/bold yellow] via Scrapling...")
        before_id = None
        channel_candidates = 0

        for page in range(1, max_pages_per_channel + 1):
            url = f"https://t.me/s/{channel}"
            if before_id:
                url += f"?before={before_id}"

            html = await loop.run_in_executor(None, fetch_stealth_html, url)
            if not html:
                break

            # Ekstrak panel & firebases
            panels = extract_panels_and_firebases(html)
            for p in panels:
                if p not in existing_urls and p not in all_candidate_panels:
                    all_candidate_panels.add(p)
                    channel_candidates += 1

            # Auto-discovery mention channel baru
            new_mentions = discover_channels_from_html(html, set(channels) | discovered_channels_total)
            discovered_channels_total.update(new_mentions)

            # Cari post ID sebelum untuk halaman berikutnya
            post_ids = [int(m) for m in re.findall(rf'data-post="{channel}/(\d+)"', html)]
            if not post_ids:
                break
            min_id = min(post_ids)
            if before_id == min_id or min_id <= 1:
                break
            before_id = min_id
            await asyncio.sleep(1.0)

        if channel_candidates > 0:
            console.print(f"  [green]+[/green] Ditemukan [bold green]{channel_candidates}[/bold green] kandidat link baru di @{channel}")
        else:
            console.print(f"  [dim]- Tidak ada link baru di @{channel}[/dim]")

    # Langkah 2b: Pindai media sosial & YouTube publik
    console.print(f"\n[bold white]Memindai {len(MONITORED_YOUTUBE_CHANNELS)} sumber YouTube / Web publik...[/bold white]")
    for yt_url in MONITORED_YOUTUBE_CHANNELS:
        yt_name = yt_url.rstrip("/").split("/")[-1]
        console.print(f"Mengakses YouTube [bold yellow]{yt_name}[/bold yellow] via Scrapling...")
        yt_html = await loop.run_in_executor(None, fetch_stealth_html, yt_url)
        if yt_html:
            yt_panels = extract_panels_and_firebases(yt_html)
            yt_count = 0
            for yp in yt_panels:
                if yp not in existing_urls and yp not in all_candidate_panels:
                    all_candidate_panels.add(yp)
                    yt_count += 1
            if yt_count > 0:
                console.print(f"  [green]+[/green] Ditemukan [bold green]{yt_count}[/bold green] kandidat link di YouTube {yt_name}")
            else:
                console.print(f"  [dim]- Tidak ada link baru di YouTube {yt_name}[/dim]")

    # Langkah 2c: Pindai Paste Sites & Code Drops (Yahoo Dorking)
    if include_pastes:
        console.print(f"\n[bold white]Memindai paste sites & code drops publik (Yahoo Dorking)...[/bold white]")
        paste_urls = await loop.run_in_executor(None, search_pastes_and_drops, DEFAULT_PASTE_DORKS[:4])
        console.print(f"  [cyan]*[/cyan] Menemukan {len(paste_urls)} URL drop potensial...")
        paste_candidates_count = 0
        for drop_u in paste_urls:
            raw_c = await loop.run_in_executor(None, fetch_stealth_html, drop_u)
            if raw_c:
                drop_panels = extract_panels_and_firebases(raw_c)
                for dp in drop_panels:
                    if dp not in existing_urls and dp not in all_candidate_panels:
                        all_candidate_panels.add(dp)
                        paste_candidates_count += 1
        if paste_candidates_count > 0:
            console.print(f"  [green]+[/green] Ditemukan [bold green]{paste_candidates_count}[/bold green] kandidat link dari code drops")
        else:
            console.print(f"  [dim]- Tidak ada link baru dari code drops[/dim]")

    # Update channel baru jika ada
    if discovered_channels_total:
        console.print(f"\n[bold green]★ Menemukan {len(discovered_channels_total)} channel baru yang berpotensi:[/bold green] [cyan]{', '.join(f'@{c}' for c in sorted(discovered_channels_total))}[/cyan]")
        save_monitored_channels(sorted(list(set(channels) | discovered_channels_total)))

    # Langkah 3: Validasi kesehatan kandidat panel
    console.print(f"\n[bold white]Memvalidasi {len(all_candidate_panels)} kandidat panel aktif...[/bold white]")
    if not all_candidate_panels:
        console.print("[dim green]Semua panel yang beredar saat ini sudah terdata. Koleksi Anda 100% up-to-date![/dim green]\n")
        return

    new_active_confirmed: List[str] = []
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), TimeElapsedColumn(), console=console) as progress:
        task = progress.add_task("[yellow]Memeriksa response status Firebase RTDB...[/yellow]", total=len(all_candidate_panels))

        for p in all_candidate_panels:
            try:
                res = await panel_validator.check_panel_url(p, timeout=5.0)
                status = res.get("overall_status")
                if status == "ACTIVE":
                    console.print(f"  [bold green][✓ ACTIVE 200][/bold green] [cyan]{p[:70]}...[/cyan]")
                    new_active_confirmed.append(p)
                elif status == "PROTECTED":
                    console.print(f"  [bold yellow][! PROTECTED][/bold yellow] [dim]{p[:70]}...[/dim]")
                else:
                    console.print(f"  [dim red][✗ DEAD][/dim red] [dim]{p[:65]}...[/dim]")
            except Exception:
                pass
            progress.advance(task)

    # Langkah 4: Sinkronisasi ke seluruh project
    if new_active_confirmed:
        sync_res = await sync_all_three_projects(new_active_confirmed)
        console.print(
            Panel(
                f"[bold green]✓ Selesai! Berhasil menambahkan {len(new_active_confirmed)} panel aktif baru![/bold green]\n"
                f"[bold cyan]Total panel aktif saat ini: {sync_res['total']} panel[/bold cyan]\n"
                f"[dim]Tersinkronisasi otomatis ke:\n"
                f"1. extracted_links.txt & extracted_links.json\n"
                f"2. {DUOLINGO_MJS_PATH}\n"
                f"3. {GEMINI_JIO_TXT_PATH}[/dim]",
                title="[bold green]Sinkronisasi Berhasil[/bold green]",
                border_style="green"
            )
        )
    else:
        console.print("\n[yellow]Kandidat yang ditemukan tidak memiliki database aktif yang dapat diakses.[/yellow]\n")

def search_pastes_and_drops(queries: Optional[List[str]] = None, timeout: float = 10.0) -> Set[str]:
    """
    Mencari tautan code drops / pastebin / rentry / gists / repositori melalui Yahoo Search tanpa API key.
    Mengekstrak URL organik dari redirect /RU=.../ dan mengonversinya ke format teks raw.
    """
    dork_list = queries or DEFAULT_PASTE_DORKS
    discovered_urls: Set[str] = set()

    for dork in dork_list:
        search_url = f"https://search.yahoo.com/search?p={urllib.parse.quote(dork)}"
        html = fetch_stealth_html(search_url, timeout=timeout)
        if not html:
            continue

        ru_matches = re.findall(r'/RU=(https?%3a%2f%2f[^/]+)/', html, re.IGNORECASE)
        unquoted = [urllib.parse.unquote(r) for r in ru_matches]
        for u in unquoted:
            if not any(k in u.lower() for k in ("yahoo.com", "bing.com", "yimg.com", "google.com", "doubleclick", "uservoice.com")):
                raw_u = convert_to_raw_url(u)
                discovered_urls.add(raw_u)

    return discovered_urls

async def run_paste_hunter(dorks: Optional[List[str]] = None) -> Dict[str, Any]:
    """
    Alur kerja Paste & Code Drop Hunter:
    1. Mencari URL kode paste / drops (Pastebin, Rentry, Gist, Telegra.ph, GitHub) via search dorks.
    2. Mengambil konten raw teks secara stealth via Scrapling Fetcher.
    3. Mengekstrak panel & database RTDB menggunakan Static Code Analyzer.
    4. Memvalidasi kesehatan database (ACTIVE 200).
    5. Melakukan auto-sync ke seluruh 3 project.
    """
    console.print(
        Panel(
            "[bold cyan]Paste & Code Drop Hunter[/bold cyan]\n"
            "[dim]Stealth Dorking & Code Drop Scraping (Pastebin, Rentry, GitHub Gists, Telegra.ph)\n"
            "Mendeteksi dan mengekstrak database Firebase RTDB & link panel secara publik tanpa kredensial.[/dim]",
            border_style="cyan",
            box=box.ROUNDED
        )
    )

    loop = asyncio.get_running_loop()
    existing_urls = storage.load_existing_urls()
    console.print(f"[dim]Koleksi panel aktif terverifikasi saat ini: [bold green]{len(existing_urls)}[/bold green] panel[/dim]\n")

    queries = dorks or DEFAULT_PASTE_DORKS
    console.print(f"[bold white]Menjalankan {len(queries)} search dorks via Scrapling...[/bold white]")

    discovered_drop_urls: Set[str] = set()
    with Progress(SpinnerColumn(), TextColumn("[yellow]Mencari paste & code drops...[/yellow]"), TimeElapsedColumn(), console=console) as progress:
        task = progress.add_task("dork", total=None)
        discovered_drop_urls = await loop.run_in_executor(None, search_pastes_and_drops, queries)
        progress.remove_task(task)

    console.print(f"[bold green]✓ Ditemukan {len(discovered_drop_urls)} URL paste / code drop potensial.[/bold green]\n")

    candidate_panels: Set[str] = set()
    for drop_url in discovered_drop_urls:
        content = await loop.run_in_executor(None, fetch_stealth_html, drop_url)
        if not content:
            continue
        extracted = extract_panels_and_firebases(content)
        for p in extracted:
            if p not in existing_urls and p not in candidate_panels:
                candidate_panels.add(p)

    console.print(f"[bold white]Total kandidat panel baru hasil static analyzer: [bold green]{len(candidate_panels)}[/bold green][/bold white]\n")

    if not candidate_panels:
        console.print("[dim green]Seluruh panel dari paste drops sudah tercatat atau tidak ada kandidat baru.[/dim green]\n")
        return {"added": 0, "candidates": 0}

    # Validasi kesehatan kandidat
    new_active_confirmed: List[str] = []
    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), TimeElapsedColumn(), console=console) as progress:
        task = progress.add_task("[yellow]Memvalidasi response status Firebase RTDB...[/yellow]", total=len(candidate_panels))

        for p in candidate_panels:
            try:
                res = await panel_validator.check_panel_url(p, timeout=5.0)
                status = res.get("overall_status")
                if status == "ACTIVE":
                    console.print(f"  [bold green][✓ ACTIVE 200][/bold green] [cyan]{p[:70]}...[/cyan]")
                    new_active_confirmed.append(p)
                elif status == "PROTECTED":
                    console.print(f"  [bold yellow][! PROTECTED][/bold yellow] [dim]{p[:70]}...[/dim]")
                else:
                    console.print(f"  [dim red][✗ DEAD][/dim red] [dim]{p[:65]}...[/dim]")
            except Exception:
                pass
            progress.advance(task)

    if new_active_confirmed:
        sync_res = await sync_all_three_projects(new_active_confirmed)
        console.print(
            Panel(
                f"[bold green]✓ Berhasil menambahkan {len(new_active_confirmed)} panel aktif baru dari Code Drops![/bold green]\n"
                f"[bold cyan]Total panel aktif saat ini: {sync_res['total']} panel[/bold cyan]\n"
                f"[dim]Tersinkronisasi otomatis ke:\n"
                f"1. extracted_links.txt & extracted_links.json\n"
                f"2. {DUOLINGO_MJS_PATH}\n"
                f"3. {GEMINI_JIO_TXT_PATH}[/dim]",
                title="[bold green]Sinkronisasi Berhasil[/bold green]",
                border_style="green"
            )
        )
        return {"added": len(new_active_confirmed), "total": sync_res["total"]}
    else:
        console.print("\n[yellow]Kandidat yang ditemukan tidak memiliki database aktif yang dapat diakses.[/yellow]\n")
        return {"added": 0, "total": len(existing_urls)}


if __name__ == "__main__":
    try:
        asyncio.run(run_scrapling_hunter(max_pages_per_channel=5))
    except KeyboardInterrupt:
        console.print("\n[yellow]Operasi dihentikan oleh pengguna.[/yellow]")
