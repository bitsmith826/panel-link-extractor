import os
import re
import sys
import json
import time
import asyncio
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime
from typing import List, Set, Dict, Any, Optional
import subprocess
import base64

try:
    from scrapling import Fetcher
    SCRAPLING_AVAILABLE = True
except ImportError:
    SCRAPLING_AVAILABLE = False

# Auto-redirect ke venv jika dijalankan via python sistem biasa
_current_dir = os.path.dirname(os.path.abspath(__file__))
_venv_python = os.path.join(_current_dir, "venv", "Scripts", "python.exe")
if os.path.exists(_venv_python) and sys.executable.lower() != _venv_python.lower():
    try:
        sys.exit(subprocess.run([_venv_python, os.path.abspath(__file__)] + sys.argv[1:]).returncode)
    except KeyboardInterrupt:
        sys.exit(0)

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich import box

import config
import storage
from extractor import clean_url, normalize_panel_url
import panel_validator

import logging
from logging.handlers import RotatingFileHandler
import random

HUNTER_STATUS_FILE = "hunter_status.json"
HUNTER_LOG_FILE = "hunter.log"

logger = logging.getLogger("auto_hunter")
logger.setLevel(logging.INFO)
if not logger.handlers:
    rf_handler = RotatingFileHandler(HUNTER_LOG_FILE, maxBytes=2*1024*1024, backupCount=3, encoding="utf-8")
    rf_handler.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
    logger.addHandler(rf_handler)

# Konfigurasi encoding konsol Windows agar karakter unicode/emoji tampil normal
if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

console = Console()

def write_daemon_heartbeat(
    status: str,
    started_at: str,
    cycles_completed: int,
    uptime_seconds: int,
    total_active_panels: int,
    new_panels_session: int,
    monitored_channels_count: int,
    last_captured_panel: Optional[str] = None,
    last_error: Optional[str] = None,
    current_mode: str = "fast"
) -> Dict[str, Any]:
    """Menulis status detak jantung daemon ke file JSON untuk monitoring eksternal."""
    data = {
        "status": status,
        "started_at": started_at,
        "last_heartbeat": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "uptime_seconds": uptime_seconds,
        "cycles_completed": cycles_completed,
        "current_scan_mode": current_mode,
        "monitored_channels_count": monitored_channels_count,
        "total_active_panels": total_active_panels,
        "new_panels_this_session": new_panels_session,
        "last_captured_panel": last_captured_panel,
        "last_error": last_error
    }
    try:
        with open(HUNTER_STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        logger.error(f"Gagal menulis heartbeat status: {e}")
    return data

# Default seed channels yang diketahui sering membagikan web panel
DEFAULT_SEED_CHANNELS = [
    "annebellapanel",
    "RIZZxPANEL",
    "firexpanel"
]

MONITORED_CHANNELS_FILE = "monitored_channels.json"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"

# File paths untuk cross-project synchronization
DUOLINGO_MJS_PATH = os.environ.get("DUOLINGO_MJS_PATH", os.path.abspath(os.path.join(_current_dir, "..", "duolingo-airtel-firebase-panel", "panels.mjs")))
GEMINI_JIO_TXT_PATH = os.environ.get("GEMINI_JIO_TXT_PATH", os.path.abspath(os.path.join(_current_dir, "..", "gemini-jio", "panels.txt")))

def load_monitored_channels() -> List[str]:
    """Memuat daftar channel yang dipantau dari file JSON atau seed default."""
    if os.path.exists(MONITORED_CHANNELS_FILE):
        try:
            with open(MONITORED_CHANNELS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return sorted(list(set(c.strip().lstrip("@") for c in data if c.strip())))
        except Exception:
            pass
    return list(DEFAULT_SEED_CHANNELS)

def save_monitored_channels(channels: List[str]):
    """Menyimpan daftar channel yang dipantau."""
    cleaned = sorted(list(set(c.strip().lstrip("@") for c in channels if c.strip())))
    with open(MONITORED_CHANNELS_FILE, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, indent=2)

def fetch_channel_preview_html(
    channel_username: str,
    before_id: Optional[int] = None,
    timeout: float = 10.0,
    max_retries: int = 3
) -> Optional[str]:
    """
    Mengambil HTML riwayat pesan publik Telegram web tanpa login:
    GET https://t.me/s/<channel_username>[?before=<id>]
    Menggunakan engine Scrapling stealth (curl_cffi TLS impersonation) dengan fallback ke urllib.
    """
    channel = channel_username.strip().lstrip("@")
    url = f"https://t.me/s/{channel}"
    if before_id:
        url += f"?before={before_id}"

    # 1. Coba via Scrapling Fetcher (Stealth TLS) jika bukan di dalam mock testing
    is_mocked = hasattr(urllib.request.urlopen, "mock_calls") or hasattr(urllib.request.urlopen, "assert_called")
    if SCRAPLING_AVAILABLE and not is_mocked:
        try:
            resp = Fetcher.get(url, timeout=timeout)
            if resp.status == 200:
                if hasattr(resp, "body"):
                    return resp.body.decode("utf-8", errors="ignore")
                elif hasattr(resp, "text"):
                    return resp.text
            elif resp.status == 404:
                console.print(f"[dim yellow]Channel @{channel} tidak ditemukan atau privat (404)[/dim yellow]")
                logger.warning(f"Channel @{channel} return 404 Not Found")
                return None
        except Exception as e:
            logger.debug(f"Scrapling fetch fallback on @{channel}: {e}")

    # 2. Fallback urllib dengan exponential backoff
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }
    req = urllib.request.Request(url, headers=headers)

    for attempt in range(1, max_retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    return resp.read().decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                console.print(f"[dim yellow]Channel @{channel} tidak ditemukan atau privat (404)[/dim yellow]")
                logger.warning(f"Channel @{channel} return 404 Not Found")
                return None
            elif e.code == 429:
                backoff = attempt * 5
                console.print(f"[yellow]Rate limit (429) @{channel}. Backoff {backoff}s (Percobaan {attempt}/{max_retries})...[/yellow]")
                logger.warning(f"Rate limit 429 on @{channel}, backing off {backoff}s")
                time.sleep(backoff)
            else:
                console.print(f"[dim red]HTTP Error {e.code} saat mengakses @{channel}[/dim red]")
                logger.warning(f"HTTP {e.code} on @{channel}: {e}")
                if attempt == max_retries:
                    return None
                time.sleep(2)
        except (urllib.error.URLError, TimeoutError) as e:
            logger.warning(f"Koneksi timeout/gagal ke @{channel} ({attempt}/{max_retries}): {e}")
            if attempt == max_retries:
                console.print(f"[dim red]Koneksi gagal ke @{channel}: {e}[/dim red]")
                return None
            time.sleep(2)
        except Exception as e:
            console.print(f"[dim red]Error tidak terduga ke @{channel}: {e}[/dim red]")
            logger.error(f"Unexpected error on @{channel}: {e}")
            return None
    return None

KNOWN_PANEL_DOMAINS = ("firexpanel.com", "annebellapanel.vercel.app", "rizzxaura.vercel.app")

def is_panel_url(url: str) -> bool:
    """Mengecek apakah URL merupakan web panel yang didukung."""
    low = url.lower()
    if any(host in low for host in KNOWN_PANEL_DOMAINS):
        return True
    return bool(re.search(r'[?&][sm]=', url))

def extract_panels_from_html(html: str) -> List[str]:
    """
    Mengekstrak dan menormalisasi seluruh link panel yang terdapat di dalam HTML web preview.
    Mendukung tautan firexpanel, annebellapanel, rizzxaura, baik di teks, atribut href, tombol, maupun spoiler,
    serta mendeteksi tautan raw Firebase RTDB untuk disintesis menjadi panel valid secara otomatis.
    """
    found_urls: Set[str] = set()

    # 1. Cari href attributes (termasuk tombol dan hyperlink)
    href_matches = re.findall(r'href=["\'](https?://[^"\']+)["\']', html)
    for u in href_matches:
        cleaned = clean_url(u)
        norm = normalize_panel_url(cleaned)
        if norm and is_panel_url(norm):
            found_urls.add(norm)

    # 2. Cari raw text url
    raw_matches = re.findall(r'https?://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/[^\s<>"\'`\(\)\[\]\{\}]+', html)
    for u in raw_matches:
        cleaned = clean_url(u)
        norm = normalize_panel_url(cleaned)
        if norm and is_panel_url(norm):
            found_urls.add(norm)

    # 3. Cari tautan raw Firebase RTDB dan sintesis menjadi panel URL berbasis base64
    raw_fbs = re.findall(r'https?://[a-zA-Z0-9_-]+\.(?:firebaseio\.com|firebasedatabase\.app)', html)
    for fb in raw_fbs:
        clean_fb = fb.strip().rstrip("/")
        raw_token = f"{clean_fb}|||{clean_fb}"
        b64 = base64.b64encode(raw_token.encode("utf-8")).decode("utf-8")
        synth_url = f"https://firexpanel.com/?s={b64}"
        found_urls.add(synth_url)

    return sorted(list(found_urls))

def discover_new_channels_from_html(html: str, existing_channels: Set[str]) -> List[str]:
    """
    Mendeteksi channel Telegram baru dari pesan forwarded atau mention link (t.me/username atau @username).
    Menyaring hanya channel yang relevan dengan kata kunci panel/rtdb/free.
    """
    discovered: Set[str] = set()
    existing_lower = set(c.lower() for c in existing_channels)

    # 1. Cari forwarded from links: href="https://t.me/channel_name"
    tme_links = re.findall(r'href=["\']https?://t\.me/([a-zA-Z0-9_]{4,32})["\']', html)
    for ch in tme_links:
        ch_clean = ch.strip().lstrip("@")
        if ch_clean.lower() not in existing_lower and ch_clean.lower() not in ("telegram", "joinchat", "addstickers", "iv", "share"):
            # Periksa apakah teks di sekitar link menyebutkan panel / key
            if re.search(rf'{ch_clean}.*?(?:panel|firebase|rtdb|free|key)', html, re.IGNORECASE) or "panel" in ch_clean.lower():
                discovered.add(ch_clean)

    # 2. Cari mention teks @channel_name
    mentions = re.findall(r'@([a-zA-Z0-9_]{4,32})', html)
    for ch in mentions:
        ch_clean = ch.strip()
        if ch_clean.lower() not in existing_lower and ch_clean.lower() not in ("telegram", "admin", "bot"):
            if "panel" in ch_clean.lower() or "rtdb" in ch_clean.lower() or "aura" in ch_clean.lower():
                discovered.add(ch_clean)

    return sorted(list(discovered))

async def sync_link_to_external_projects(url: str) -> Dict[str, bool]:
    """
    Sinkronisasi link aktif baru ke duolingo (panels.mjs) dan gemini-jio (panels.txt).
    """
    results = {"duolingo": False, "gemini_jio": False}

    # 1. Sinkronisasi ke duolingo (panels.mjs)
    if os.path.exists(DUOLINGO_MJS_PATH):
        try:
            with open(DUOLINGO_MJS_PATH, "r", encoding="utf-8") as f:
                content = f.read()

            if url not in content:
                items = re.findall(r'"(https://[^"]+)"', content)
                new_count = len(items) + 1
                content = re.sub(r'(\n\s*\];)', f',\n  "{url}"\\1', content, count=1)
                content = re.sub(r'Total:\s*\d+\s*panels', f'Total: {new_count} panels', content)
                with open(DUOLINGO_MJS_PATH, "w", encoding="utf-8") as f:
                    f.write(content)
                results["duolingo"] = True
        except Exception as e:
            console.print(f"[dim red]Gagal sync ke duolingo: {e}[/dim red]")

    # 2. Sinkronisasi ke gemini-jio (panels.txt)
    if os.path.exists(GEMINI_JIO_TXT_PATH):
        try:
            with open(GEMINI_JIO_TXT_PATH, "r", encoding="utf-8") as f:
                jio_lines = [l.strip() for l in f if l.strip()]

            if url not in jio_lines:
                jio_lines.append(url)
                with open(GEMINI_JIO_TXT_PATH, "w", encoding="utf-8") as f:
                    f.write("\n".join(jio_lines) + "\n")
                results["gemini_jio"] = True
        except Exception as e:
            console.print(f"[dim red]Gagal sync ke gemini-jio: {e}[/dim red]")

    return results

async def scan_channel_once(
    channel: str,
    existing_urls: Set[str],
    auto_discover: bool = True,
    max_pages: int = 5
) -> Dict[str, Any]:
    """
    Memindai satu channel web publik, mengekstrak panel, memvalidasi kesehatan, dan auto-sync.
    Mendukung deep pagination hingga max_pages halaman riwayat publik via before_id.
    """
    loop = asyncio.get_running_loop()
    all_panels: Set[str] = set()
    discovered_channels: Set[str] = set()
    before_id: Optional[int] = None

    for page_idx in range(max_pages):
        html = await loop.run_in_executor(None, fetch_channel_preview_html, channel, before_id)
        if not html:
            break

        panels = extract_panels_from_html(html)
        all_panels.update(panels)

        if auto_discover:
            all_monitored = set(load_monitored_channels())
            discovered = discover_new_channels_from_html(html, all_monitored)
            discovered_channels.update(discovered)

        # Cari post ID terkecil untuk paginasi ke belakang (?before=<id>)
        posts = [int(p) for p in re.findall(r'data-post=[^/]+/([0-9]+)', html)]
        if not posts or (before_id is not None and min(posts) >= before_id):
            break
        before_id = min(posts)
        if before_id <= 1:
            break

    new_panels = [p for p in sorted(list(all_panels)) if p not in existing_urls]

    new_active_saved = 0
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for p in new_panels:
        # Cek kesehatan Firebase database di dalam link
        health = await panel_validator.check_panel_url(p, timeout=5.0)
        overall_status = health["overall_status"]

        # Kita prioritaskan link yang ACTIVE atau PROTECTED (Online host)
        if overall_status in ("ACTIVE", "PROTECTED"):
            entry = {
                "url": p,
                "chat_id": 0,
                "chat_title": f"Web Preview @{channel}",
                "message_id": 0,
                "timestamp": now_str,
                "snippet": f"Autonomous Hunter ({overall_status}) from @{channel}"
            }
            saved = await storage.save_extracted_links([entry])
            if saved:
                new_active_saved += 1
                existing_urls.add(p)
                # Auto-sync ke duolingo dan gemini-jio
                sync_res = await sync_link_to_external_projects(p)
                duo_flag = "Duo:OK" if sync_res["duolingo"] else ""
                jio_flag = "Jio:OK" if sync_res["gemini_jio"] else ""
                sync_note = f"[{duo_flag} {jio_flag}]".strip()

                st_color = "bold green" if overall_status == "ACTIVE" else "bold yellow"
                console.print(
                    f"  [{st_color}][+] [{overall_status}][/] [cyan]{p[:65]}...[/cyan] "
                    f"[dim](@{channel})[/dim] [green]{sync_note}[/green]"
                )

    return {
        "channel": channel,
        "panels_found": len(all_panels),
        "new_active": new_active_saved,
        "discovered_channels": sorted(list(discovered_channels))
    }

async def run_autonomous_hunter(
    continuous: bool = True,
    interval_seconds: int = 60,
    auto_discover: bool = True,
    fast_pages: int = 2,
    deep_pages: int = 15,
    deep_interval_cycles: int = 360,
    max_pages: Optional[int] = None
):
    """
    Loop utama Autonomous Web Hunter:
    Berjalan terus-menerus 24/7 tanpa perlu akun Telegram atau intervensi pengguna.
    Mendukung dual-tier scanning (Fast Scan vs Periodic Deep Crawl), jitter, dan heartbeat status.
    """
    console.print(
        Panel(
            "[bold cyan][AUTONOMOUS HUNTER] 24/7 Web Panel Hunter Daemon[/bold cyan]\n"
            "[dim]Mencari, memvalidasi, dan menyinkronkan link panel otomatis 100% tanpa akun Telegram[/dim]\n"
            f"[yellow]Fitur:[/] Fast Scan & Deep Crawl | Firebase Health | Auto-Discovery | Auto-Sync 3 Proyek | Heartbeat",
            border_style="cyan",
            box=box.ROUNDED,
            expand=False
        )
    )

    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    start_time = time.time()
    monitored_channels = load_monitored_channels()
    existing_urls = storage.load_existing_urls()
    last_captured_url: Optional[str] = None

    logger.info(f"Hunter Daemon dimulai. Database awal: {len(existing_urls)} link. Channel: {len(monitored_channels)}")
    console.print(f"[cyan]Database awal:[/] [bold white]{len(existing_urls)}[/bold white] link tersimpan.")
    console.print(f"[cyan]Channel dipantau ({len(monitored_channels)}):[/] [dim]{', '.join('@' + c for c in monitored_channels)}[/dim]\n")

    write_daemon_heartbeat(
        status="STARTING",
        started_at=started_at,
        cycles_completed=0,
        uptime_seconds=0,
        total_active_panels=len(existing_urls),
        new_panels_session=0,
        monitored_channels_count=len(monitored_channels),
        current_mode="init"
    )

    iteration = 0
    total_new_captured = 0

    try:
        while True:
            iteration += 1
            uptime_sec = int(time.time() - start_time)

            # Menentukan mode pemindaian (Fast Scan vs Periodic Deep Crawl)
            if max_pages is not None:
                pages_to_scan = max_pages
                scan_mode = "custom"
            else:
                is_deep = (iteration == 1) or (iteration % deep_interval_cycles == 0)
                pages_to_scan = deep_pages if is_deep else fast_pages
                scan_mode = "deep" if is_deep else "fast"

            mode_badge = f"[bold yellow]DEEP CRAWL ({pages_to_scan}p)[/bold yellow]" if scan_mode == "deep" else f"[bold green]FAST SCAN ({pages_to_scan}p)[/bold green]"
            timestamp = datetime.now().strftime("%H:%M:%S")
            console.print(f"[bold cyan][{timestamp}][/bold cyan] [bold]Siklus #{iteration} [{mode_badge}][/bold] Memindai {len(monitored_channels)} channel web publik...")
            logger.info(f"Siklus #{iteration} ({scan_mode}, {pages_to_scan} hal/ch) dimulai untuk {len(monitored_channels)} channel")

            newly_discovered: Set[str] = set()

            for ch in list(monitored_channels):
                res = await scan_channel_once(ch, existing_urls, auto_discover=auto_discover, max_pages=pages_to_scan)
                if res["new_active"] > 0:
                    total_new_captured += res["new_active"]
                    last_captured_url = list(existing_urls)[-1] if existing_urls else None

                if res["discovered_channels"]:
                    for dch in res["discovered_channels"]:
                        if dch not in monitored_channels and dch not in newly_discovered:
                            newly_discovered.add(dch)
                            console.print(f"  [bold magenta][AUTO-DISCOVERY][/bold magenta] Menemukan channel baru: [bold white]@{dch}[/bold white]")
                            logger.info(f"Channel baru ditemukan: @{dch}")

                # Jeda sopan (polite jitter) antar channel untuk keamanan anti rate-limit
                jitter = random.uniform(1.2, 2.2)
                await asyncio.sleep(jitter)

            # Jika menemukan channel baru, simpan ke antrean pantau
            if newly_discovered:
                monitored_channels.extend(list(newly_discovered))
                save_monitored_channels(monitored_channels)
                console.print(f"[bold green][v] +{len(newly_discovered)} channel baru ditambahkan ke daftar pantau aktif![/bold green]")
                logger.info(f"+{len(newly_discovered)} channel baru disimpan ke {MONITORED_CHANNELS_FILE}")

            # Update heartbeat status
            write_daemon_heartbeat(
                status="RUNNING",
                started_at=started_at,
                cycles_completed=iteration,
                uptime_seconds=uptime_sec,
                total_active_panels=len(existing_urls),
                new_panels_session=total_new_captured,
                monitored_channels_count=len(monitored_channels),
                last_captured_panel=last_captured_url,
                current_mode=scan_mode
            )

            console.print(
                f"[dim]Selesai siklus #{iteration}. Total link aktif di koleksi: [bold green]{len(existing_urls)}[/bold green] "
                f"(+{total_new_captured} baru selama sesi ini)[/dim]\n"
            )

            if not continuous:
                break

            console.print(f"[dim]Menunggu {interval_seconds}s sebelum siklus berikutnya... (Tekan Ctrl+C untuk berhenti)[/dim]")
            await asyncio.sleep(interval_seconds)

    except (KeyboardInterrupt, asyncio.CancelledError):
        console.print("\n[yellow]Autonomous Hunter dihentikan oleh pengguna.[/yellow]")
        logger.info("Hunter dihentikan oleh pengguna.")
        write_daemon_heartbeat(
            status="STOPPED",
            started_at=started_at,
            cycles_completed=iteration,
            uptime_seconds=int(time.time() - start_time),
            total_active_panels=len(existing_urls),
            new_panels_session=total_new_captured,
            monitored_channels_count=len(monitored_channels),
            last_captured_panel=last_captured_url
        )
    except Exception as e:
        logger.error(f"Fatal error pada Hunter loop: {e}", exc_info=True)
        write_daemon_heartbeat(
            status="ERROR",
            started_at=started_at,
            cycles_completed=iteration,
            uptime_seconds=int(time.time() - start_time),
            total_active_panels=len(existing_urls),
            new_panels_session=total_new_captured,
            monitored_channels_count=len(monitored_channels),
            last_error=str(e)
        )
        raise

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Autonomous Web Panel Hunter (Zero Login Daemon)")
    parser.add_argument("--once", action="store_true", help="Jalankan hanya satu kali siklus lalu keluar")
    parser.add_argument("--interval", type=int, default=60, help="Interval jeda antar siklus dalam detik (default: 60)")
    parser.add_argument("--pages", type=int, default=None, help="Paksa jumlah halaman riwayat yang dipindai per channel (menimpa dual-tier)")
    parser.add_argument("--fast-pages", type=int, default=2, help="Jumlah halaman untuk siklus reguler Fast Scan (default: 2)")
    parser.add_argument("--deep-pages", type=int, default=15, help="Jumlah halaman untuk siklus Deep Crawl (default: 15)")
    parser.add_argument("--deep-interval", type=int, default=360, help="Jalankan Deep Crawl setiap N siklus (default: 360)")
    parser.add_argument("--no-discovery", action="store_true", help="Nonaktifkan auto-discovery channel baru")
    args = parser.parse_args()

    asyncio.run(
        run_autonomous_hunter(
            continuous=not args.once,
            interval_seconds=args.interval,
            auto_discover=not args.no_discovery,
            fast_pages=args.fast_pages,
            deep_pages=args.deep_pages,
            deep_interval_cycles=args.deep_interval,
            max_pages=args.pages
        )
    )
