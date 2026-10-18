import os
import re
import json
import base64
import urllib.parse
import urllib.request
import urllib.error
import asyncio
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn
from rich.prompt import Prompt, Confirm
from rich import box

import config
import storage

console = Console()

def decode_base64_safely(raw_b64: str) -> Optional[str]:
    """
    Mendekode base64 string dengan toleransi padding dan URL-encoding.
    """
    cleaned = urllib.parse.unquote(raw_b64.strip())
    # Tambahkan padding jika panjang bukan kelipatan 4
    missing_padding = len(cleaned) % 4
    if missing_padding:
        cleaned += "=" * (4 - missing_padding)
    try:
        decoded_bytes = base64.b64decode(cleaned)
        return decoded_bytes.decode("utf-8", errors="ignore")
    except Exception:
        # Coba urlsafe_b64decode jika standar gagal
        try:
            decoded_bytes = base64.urlsafe_b64decode(cleaned)
            return decoded_bytes.decode("utf-8", errors="ignore")
        except Exception:
            return None

def extract_payload_from_panel_url(panel_url: str) -> Tuple[str, Optional[str]]:
    """
    Mendeteksi tipe panel ('s' untuk single, 'm' untuk multi) dan mengembalikan (tipe, raw_b64_payload).
    """
    clean = panel_url.strip()
    match_s = re.search(r'[?&]s=([^&#\s]+)', clean)
    if match_s:
        return "single", match_s.group(1)

    match_m = re.search(r'[?&]m=([^&#\s]+)', clean)
    if match_m:
        return "multi", match_m.group(1)

    return "unknown", None

def parse_panel_credentials(panel_url: str) -> List[Dict[str, str]]:
    """
    Mengurai panel URL menjadi daftar pasangan database:
    [{"db_url": "...", "auth_key": "...", "source_url": panel_url, "type": "single|multi"}]
    """
    results: List[Dict[str, str]] = []
    panel_type, payload = extract_payload_from_panel_url(panel_url)

    if not payload:
        return results

    decoded = decode_base64_safely(payload)
    if not decoded:
        return results

    if panel_type == "single":
        if "|||" in decoded:
            parts = decoded.split("|||", 1)
            u, k = parts[0].strip(), parts[1].strip()
        else:
            u, k = decoded.strip(), decoded.strip()
        
        if u:
            results.append({
                "db_url": u,
                "auth_key": k,
                "source_url": panel_url,
                "type": "single"
            })

    elif panel_type == "multi":
        try:
            data = json.loads(decoded)
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        u = item.get("url", "").strip()
                        k = item.get("key", "").strip() or u
                        if u:
                            results.append({
                                "db_url": u,
                                "auth_key": k,
                                "source_url": panel_url,
                                "type": "multi"
                            })
        except Exception:
            pass

    return results

def check_firebase_endpoint_sync(db_url: str, auth_key: str, timeout: float = 6.0) -> Dict[str, Any]:
    """
    Melakukan shallow HTTP request ke Firebase RTDB endpoint:
    GET <db_url>/.json?shallow=true&auth=<auth_key>
    """
    clean_url = db_url.strip().rstrip("/")
    if not clean_url.startswith("http://") and not clean_url.startswith("https://"):
        clean_url = "https://" + clean_url

    test_target = f"{clean_url}/.json?shallow=true"
    if auth_key:
        test_target += f"&auth={urllib.parse.quote(auth_key)}"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        req = urllib.request.Request(test_target, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:

            status_code = resp.status
            return {
                "status": "ACTIVE",
                "code": status_code,
                "message": "Accessible / Database Open",
                "db_url": clean_url
            }
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return {
                "status": "PROTECTED",
                "code": e.code,
                "message": "Auth Required (Host is Online)",
                "db_url": clean_url
            }
        elif e.code == 404:
            return {
                "status": "DEAD",
                "code": 404,
                "message": "Database Not Found",
                "db_url": clean_url
            }
        else:
            return {
                "status": "DEAD",
                "code": e.code,
                "message": f"HTTP Error {e.code}",
                "db_url": clean_url
            }
    except urllib.error.URLError as e:
        return {
            "status": "DEAD",
            "code": 0,
            "message": f"Connection Error: {e.reason}",
            "db_url": clean_url
        }
    except Exception as e:
        return {
            "status": "DEAD",
            "code": 0,
            "message": f"Error: {str(e)[:50]}",
            "db_url": clean_url
        }

async def check_firebase_endpoint(db_url: str, auth_key: str, timeout: float = 6.0) -> Dict[str, Any]:
    """Wrapper asinkron untuk pemeriksaan endpoint."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, check_firebase_endpoint_sync, db_url, auth_key, timeout)

async def check_panel_url(panel_url: str, timeout: float = 6.0) -> Dict[str, Any]:
    """
    Mengecek panel URL dan semua database Firebase yang ada di dalamnya.
    """
    creds = parse_panel_credentials(panel_url)
    if not creds:
        return {
            "panel_url": panel_url,
            "overall_status": "INVALID",
            "details": [],
            "message": "Format base64 atau parameter tidak valid"
        }

    tasks = [check_firebase_endpoint(item["db_url"], item["auth_key"], timeout) for item in creds]
    results = await asyncio.gather(*tasks, return_exceptions=False)

    has_active = any(r["status"] == "ACTIVE" for r in results)
    has_protected = any(r["status"] == "PROTECTED" for r in results)

    if has_active:
        overall = "ACTIVE"
    elif has_protected:
        overall = "PROTECTED"
    else:
        overall = "DEAD"

    return {
        "panel_url": panel_url,
        "overall_status": overall,
        "details": results,
        "db_count": len(results)
    }

async def validate_panel_urls_batch(
    urls: List[str],
    concurrency: int = 15,
    timeout: float = 6.0,
    show_progress: bool = True
) -> List[Dict[str, Any]]:
    """
    Memvalidasi kumpulan URL panel dengan batasan concurrency.
    """
    semaphore = asyncio.Semaphore(concurrency)
    results: List[Dict[str, Any]] = []

    async def sem_task(url: str, progress, task_id):
        async with semaphore:
            res = await check_panel_url(url, timeout=timeout)
            if progress and task_id is not None:
                progress.advance(task_id, 1)
            return res

    if show_progress:
        with Progress(
            SpinnerColumn(spinner_name="dots"),
            TextColumn("[bold cyan]{task.description}[/bold cyan]"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TextColumn("({task.completed}/{task.total})"),
            TimeElapsedColumn(),
            console=console
        ) as progress:
            task_id = progress.add_task("Memvalidasi panel...", total=len(urls))
            tasks = [sem_task(u, progress, task_id) for u in urls]
            results = await asyncio.gather(*tasks)
    else:
        tasks = [sem_task(u, None, None) for u in urls]
        results = await asyncio.gather(*tasks)

    return results

async def run_panel_validator_cli(limit: Optional[int] = None, non_interactive: bool = False):
    """
    Menu interaktif untuk menjalankan validasi panel.
    """
    console.print(
        Panel(
            "[bold cyan]Web Panel & Firebase RTDB Health Validator[/bold cyan]\n"
            "[dim]Mengecek status keaktifan database Firebase pada link panel yang tersimpan[/dim]",
            border_style="cyan",
            box=box.ROUNDED,
            expand=False
        )
    )

    if non_interactive:
        choice = "1"
    else:
        # 1. Pilih Sumber URL
        console.print("[bold yellow]Pilih Sumber URL untuk Divalidasi:[/bold yellow]")
        console.print(f"  [bold green]1.[/bold green] File Utama ([cyan]{config.OUTPUT_FILE_TXT}[/cyan])")
        console.print("  [bold green]2.[/bold green] File Hasil Generator ([cyan]generated_panels.txt[/cyan])")
        console.print("  [bold green]3.[/bold green] Input / Tempel URL Manual")
        console.print("  [bold red]0.[/bold red] Kembali ke Menu Utama\n")

        choice = Prompt.ask("Pilih sumber", choices=["1", "2", "3", "0"], default="1")
        if choice == "0":
            return


    urls_to_test: List[str] = []
    if choice == "1":
        if not os.path.exists(config.OUTPUT_FILE_TXT):
            console.print(f"[bold red]File {config.OUTPUT_FILE_TXT} belum ada.[/bold red]")
            return
        with open(config.OUTPUT_FILE_TXT, "r", encoding="utf-8") as f:
            urls_to_test = [line.strip() for line in f if line.strip().startswith("http")]

    elif choice == "2":
        gen_file = "generated_panels.txt"
        if not os.path.exists(gen_file):
            console.print(f"[bold red]File {gen_file} belum ada.[/bold red]")
            return
        with open(gen_file, "r", encoding="utf-8") as f:
            urls_to_test = [line.strip() for line in f if line.strip().startswith("http")]

    elif choice == "3":
        console.print("[yellow]Masukkan satu URL panel atau beberapa URL (tekan Enter 2x untuk selesai):[/yellow]")
        lines = []
        while True:
            try:
                line = input().strip()
                if not line:
                    if lines:
                        break
                    continue
                lines.append(line)
            except EOFError:
                break
        urls_to_test = [l for l in lines if l.startswith("http")]

    if not urls_to_test:
        console.print("[yellow]Tidak ada URL yang ditemukan untuk diuji.[/yellow]")
        return

    console.print(f"[cyan]Ditemukan [bold white]{len(urls_to_test)}[/bold white] URL panel.[/cyan]")
    
    if limit and limit < len(urls_to_test):
        urls_to_test = urls_to_test[:limit]
        console.print(f"[dim]Dibatasi ke {limit} URL pertama sesuai konfigurasi.[/dim]")
    elif not non_interactive and len(urls_to_test) > 50 and choice != "3":
        limit_input = Prompt.ask(
            f"Berapa link yang ingin diuji? (1-{len(urls_to_test)})",
            default=str(min(50, len(urls_to_test)))
        )
        try:
            val = int(limit_input)
            if 0 < val <= len(urls_to_test):
                urls_to_test = urls_to_test[:val]
        except ValueError:
            pass


    console.print(f"\n[bold green]Memulai pengujian {len(urls_to_test)} panel...[/bold green]")
    results = await validate_panel_urls_batch(urls_to_test, concurrency=12, timeout=5.0)

    # Rekapitulasi Status
    active_panels = [r for r in results if r["overall_status"] == "ACTIVE"]
    protected_panels = [r for r in results if r["overall_status"] == "PROTECTED"]
    dead_panels = [r for r in results if r["overall_status"] == "DEAD"]
    invalid_panels = [r for r in results if r["overall_status"] == "INVALID"]

    # Tabel Laporan Hasil
    table = Table(box=box.ROUNDED, border_style="cyan")
    table.add_column("No", style="dim", width=4)
    table.add_column("Status", width=14)
    table.add_column("Tipe", width=8)
    table.add_column("DB Endpoint & Catatan", style="dim")
    table.add_column("Panel URL", style="cyan")

    preview_items = results[:25]
    for idx, r in enumerate(preview_items):
        st = r["overall_status"]
        if st == "ACTIVE":
            status_badge = "[bold green]🟢 ACTIVE[/bold green]"
        elif st == "PROTECTED":
            status_badge = "[bold yellow]🟡 PROTECTED[/bold yellow]"
        elif st == "DEAD":
            status_badge = "[bold red]🔴 DEAD[/bold red]"
        else:
            status_badge = "[bold white]⚪ INVALID[/bold white]"

        detail_text = ""
        ptype = "Single"
        if r.get("details"):
            first_db = r["details"][0]
            db_domain = urllib.parse.urlparse(first_db.get("db_url", "")).netloc
            detail_text = f"{db_domain} ({first_db.get('code', '-')})"
            if r.get("db_count", 1) > 1:
                ptype = f"Multi({r['db_count']})"

        short_url = r["panel_url"] if len(r["panel_url"]) <= 55 else r["panel_url"][:52] + "..."
        table.add_row(str(idx + 1), status_badge, ptype, detail_text, short_url)

    console.print(table)
    if len(results) > 25:
        console.print(f"[dim]... dan {len(results) - 25} hasil lainnya.[/dim]")

    # Ringkasan Akhir
    summary = Table(box=box.ROUNDED, show_header=False)
    summary.add_column("Metrik", style="bold white", width=25)
    summary.add_column("Jumlah", justify="right")
    summary.add_row("Total Panel Diuji", f"[bold white]{len(results)}[/bold white]")
    summary.add_row("🟢 Active (Open DB)", f"[bold green]{len(active_panels)}[/bold green]")
    summary.add_row("🟡 Protected (Online / Auth)", f"[bold yellow]{len(protected_panels)}[/bold yellow]")
    summary.add_row("🔴 Dead / Offline", f"[bold red]{len(dead_panels)}[/bold red]")
    summary.add_row("⚪ Invalid Format", f"[dim]{len(invalid_panels)}[/dim]")

    console.print(Panel(summary, title="[bold green]Hasil Validasi Kesehatan Panel[/bold green]", border_style="green", expand=False))

    # Opsi Simpan Panel Aktif
    active_and_protected = [r["panel_url"] for r in (active_panels + protected_panels)]
    should_save = False
    if active_and_protected:
        if non_interactive:
            should_save = True
        else:
            should_save = Confirm.ask("\nSimpan link yang online / aktif ke file terpisah (active_panels.txt)?", default=True)

    if should_save and active_and_protected:
        out_file = "active_panels.txt"
        with open(out_file, "w", encoding="utf-8") as f:
            for u in sorted(list(set(active_and_protected))):
                f.write(u + "\n")
        console.print(f"[bold green]✓ Berhasil menyimpan {len(set(active_and_protected))} panel online ke {out_file}![/bold green]")

    console.print()

