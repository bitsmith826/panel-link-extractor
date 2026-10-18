import sys
import os
import subprocess

# Auto-redirect ke venv jika dijalankan via python sistem biasa
_current_dir = os.path.dirname(os.path.abspath(__file__))
_venv_python = os.path.join(_current_dir, "venv", "Scripts", "python.exe")
if os.path.exists(_venv_python) and sys.executable.lower() != _venv_python.lower():
    try:
        sys.exit(subprocess.run([_venv_python, os.path.abspath(__file__)] + sys.argv[1:]).returncode)
    except KeyboardInterrupt:
        sys.exit(0)

import re
import shutil
import getpass
import asyncio
import argparse
from datetime import datetime
from typing import List, Dict, Any, Optional

import qrcode
from telethon import TelegramClient, events, utils
from telethon.sessions import StringSession
from telethon.tl.types import User, Channel, Chat
from telethon.tl.functions.messages import ImportChatInviteRequest, CheckChatInviteRequest
from telethon.errors import UserAlreadyParticipantError, SessionPasswordNeededError, RPCError, FloodWaitError
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Prompt
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn
from rich import box

# Konfigurasi encoding konsol Windows agar karakter unicode/emoji tampil normal
if sys.platform.startswith("win"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

import config
import storage
from extractor import extract_links_from_message
import panel_generator
import panel_validator
import auto_hunter


console = Console()

TARGET_LIST = [
    {
        "id": "firex",
        "name": "FirexPanel (Channel Backup)",
        "target": "https://t.me/+fHREaFYwZUwzODU1",
        "prefix": "firexpanel.com/"
    },
    {
        "id": "annebella",
        "name": "AnneBellaPanel (@annebellapanel)",
        "target": "@annebellapanel",
        "prefix": "annebellapanel.vercel.app/"
    },
    {
        "id": "rizzx",
        "name": "RizzxAura Panel (@RIZZxPANEL)",
        "target": "@RIZZxPANEL",
        "prefix": "rizzxaura.vercel.app/"
    }
]

def print_banner(account_name: str = None, total_saved: int = 0):
    info_text = "[bold cyan]Telegram Panel Link Extractor & Live Monitor[/bold cyan]"
    if account_name:
        sub_info = f"[dim]Akun: [bold white]{account_name}[/bold white] | Total Link Tersimpan: [bold green]{total_saved}[/bold green][/dim]"
    else:
        sub_info = "[dim]Ekstraktor & Listener link panel otomatis dari channel Telegram[/dim]"
    
    console.print(Panel(f"{info_text}\n{sub_info}", border_style="cyan", expand=False, box=box.ROUNDED))

def validate_credentials():
    if not config.API_ID or not config.API_HASH or config.API_HASH == "your_api_hash_here":
        console.print(
            Panel(
                "[bold red]Error: API_ID atau API_HASH belum dikonfigurasi di file .env![/bold red]",
                title="[bold yellow]Konfigurasi Diperlukan[/bold yellow]",
                border_style="red"
            )
        )
        sys.exit(1)

def backup_session(client: TelegramClient):
    try:
        os.makedirs("backups", exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        session_file = f"{config.SESSION_NAME}.session"
        if os.path.exists(session_file):
            shutil.copy2(session_file, os.path.join("backups", f"{config.SESSION_NAME}_{timestamp}.session"))

        try:
            str_session = StringSession.save(client.session)
            if str_session:
                with open("session_backup.txt", "w", encoding="utf-8") as f:
                    f.write(f"# CADANGAN LOGIN TELEGRAM ANDA ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})\n")
                    f.write(f"STRING_SESSION={str_session}\n")
        except Exception:
            pass
    except Exception:
        pass

async def resolve_target(client: TelegramClient, target_str: str):
    """Mendukung invite link (+hash) maupun public username (@username)."""
    target_str = str(target_str).strip()
    match = re.search(r'(?:t\.me/\+|t\.me/joinchat/)([a-zA-Z0-9_-]+)', target_str)
    
    if match:
        invite_hash = match.group(1)
        try:
            check = await client(CheckChatInviteRequest(invite_hash))
            if hasattr(check, 'chat') and check.chat:
                return check.chat
        except Exception:
            pass

        try:
            joined = await client(ImportChatInviteRequest(invite_hash))
            if joined.chats:
                return joined.chats[0]
        except UserAlreadyParticipantError:
            pass
        except Exception:
            pass

    cleaned = target_str.replace("https://t.me/", "")
    try:
        return await client.get_entity(cleaned)
    except Exception:
        return None

async def create_telegram_client() -> TelegramClient:
    """Inisialisasi TelegramClient dengan sesi tersimpan."""
    validate_credentials()
    session_target = config.SESSION_NAME
    if config.STRING_SESSION:
        session_target = StringSession(config.STRING_SESSION)

    client = TelegramClient(
        session_target,
        config.API_ID,
        config.API_HASH,
        device_model="Desktop",
        system_version="Windows 10 x64",
        app_version="4.16.8",
        lang_code="en",
        system_lang_code="en"
    )

    await client.connect()
    if not await client.is_user_authorized():
        console.print("[bold red]Sesi belum login. Jalankan script secara manual untuk login terlebih dahulu.[/bold red]")
        sys.exit(1)

    backup_session(client)
    return client

async def scrape_target(client: TelegramClient, target_info: dict, existing_urls: set, limit: Optional[int] = None):
    target_str = target_info["target"]
    target_name = target_info["name"]
    target_prefix = target_info["prefix"]

    entity = await resolve_target(client, target_str)
    if not entity:
        console.print(f"[bold red]✗ Gagal mengakses target:[/bold red] {target_name}")
        return 0, 0, 0

    group_title = getattr(entity, 'title', target_name)
    messages_scanned = 0
    new_links_saved = 0
    duplicate_skipped = 0

    with Progress(
        SpinnerColumn(spinner_name="dots"),
        TextColumn("[bold cyan]{task.description}[/bold cyan]"),
        TextColumn("• [dim]{task.fields[scanned]} pesan dipindai[/dim]"),
        TextColumn("• [bold green]+{task.fields[new_links]} baru[/bold green]"),
        TextColumn("• [yellow]{task.fields[dupes]} duplikat[/yellow]"),
        TimeElapsedColumn(),
        console=console,
        transient=True
    ) as progress:
        task_id = progress.add_task(
            f"Memindai {group_title}...",
            scanned=0,
            new_links=0,
            dupes=0
        )

        batch_counter = 0
        try:
            async for msg in client.iter_messages(entity, limit=limit):
                messages_scanned += 1
                batch_counter += 1

                if batch_counter >= 25:
                    await asyncio.sleep(0.2)
                    batch_counter = 0

                progress.update(
                    task_id,
                    scanned=messages_scanned,
                    new_links=new_links_saved,
                    dupes=duplicate_skipped
                )

                text = msg.raw_text or msg.text or ""
                keyword_check = "rizzxaura" if "rizzx" in target_prefix else ("annebellapanel" if "annebella" in target_prefix else "firexpanel")
                if keyword_check not in text.lower():
                    has_entity_match = False
                    if msg.entities:
                        for ent in msg.entities:
                            if hasattr(ent, 'url') and ent.url and keyword_check in ent.url.lower():
                                has_entity_match = True
                                break
                    if not has_entity_match and getattr(msg, 'buttons', None):
                        for row in msg.buttons:
                            for btn in row:
                                if getattr(btn, 'url', None) and keyword_check in btn.url.lower():
                                    has_entity_match = True
                                    break
                    if not has_entity_match:
                        continue

                found_urls = extract_links_from_message(msg, target_prefix=target_prefix)
                if not found_urls:
                    continue

                date_str = msg.date.strftime("%Y-%m-%d %H:%M:%S") if msg.date else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                entries_to_save = []

                for url in found_urls:
                    if url in storage.seen_urls:
                        duplicate_skipped += 1
                        continue

                    new_links_saved += 1
                    entries_to_save.append({
                        "url": url,
                        "chat_id": utils.get_peer_id(entity),
                        "chat_title": group_title,
                        "message_id": msg.id,
                        "timestamp": date_str,
                        "snippet": text.strip()[:150]
                    })

                if entries_to_save:
                    await storage.save_extracted_links(entries_to_save)
                    progress.update(
                        task_id,
                        scanned=messages_scanned,
                        new_links=new_links_saved,
                        dupes=duplicate_skipped
                    )

        except FloodWaitError as e:
            console.print(f"[bold yellow]Telegram meminta jeda {e.seconds}s. Menunggu...[/bold yellow]")
            await asyncio.sleep(e.seconds)
        except Exception as e:
            console.print(f"[bold red]Error saat membaca {group_title}:[/bold red] {e}")

    console.print(
        f"  [bold green]✓[/bold green] [bold white]{group_title}[/bold white]: "
        f"[cyan]{messages_scanned}[/cyan] pesan dipindai | "
        f"[bold green]+{new_links_saved}[/bold green] link baru | "
        f"[yellow]{duplicate_skipped}[/yellow] duplikat"
    )

    return messages_scanned, new_links_saved, duplicate_skipped

async def start_live_listener(client: TelegramClient, targets_to_run: List[dict]):
    """
    Mode Live Listener Daemon: Memantau pesan Telegram secara real-time.
    Ketika pesan baru masuk di salah satu channel target, link langsung diekstrak dan disimpan.
    """
    console.print("\n[bold cyan]Menginisialisasi Live Real-Time Listener...[/bold cyan]")
    
    resolved_entities = []
    entity_target_map = {}

    for t in targets_to_run:
        ent = await resolve_target(client, t["target"])
        if ent:
            peer_id = utils.get_peer_id(ent)
            resolved_entities.append(ent)
            entity_target_map[peer_id] = {
                "title": getattr(ent, 'title', t["name"]),
                "prefix": t["prefix"]
            }
            console.print(f"  [bold green]✓[/bold green] Terhubung ke: [bold white]{getattr(ent, 'title', t['name'])}[/bold white]")
        else:
            console.print(f"  [bold red]✗[/bold red] Gagal menghubungkan target: {t['name']}")

    if not resolved_entities:
        console.print("[bold red]Tidak ada channel target yang berhasil dihubungkan untuk live listener.[/bold red]")
        return

    existing_urls = storage.load_existing_urls()
    console.print(
        Panel(
            f"[bold green]Live Listener Aktif & Siap Memantau {len(resolved_entities)} Channel![/bold green]\n"
            f"[dim]Total link tersimpan saat ini: [bold cyan]{len(existing_urls)}[/bold cyan] link\n"
            "Setiap ada link baru yang dikirim di channel, link akan otomatis diekstrak & disimpan.\n"
            "[yellow]Tekan Ctrl+C untuk menghentikan listener.[/yellow][/dim]",
            border_style="green",
            box=box.ROUNDED,
            expand=False
        )
    )

    @client.on(events.NewMessage(chats=resolved_entities))
    async def handler(event):
        try:
            msg = event.message
            peer_id = utils.get_peer_id(event.chat)
            info = entity_target_map.get(peer_id, {"title": "Unknown Channel", "prefix": ""})
            group_title = info["title"]
            target_prefix = info["prefix"]

            text = msg.raw_text or msg.text or ""
            keyword_check = "rizzxaura" if "rizzx" in target_prefix else ("annebellapanel" if "annebella" in target_prefix else "firexpanel")
            
            # Cek teks, entitas, atau tombol
            has_match = keyword_check in text.lower()
            if not has_match and msg.entities:
                for ent in msg.entities:
                    if hasattr(ent, 'url') and ent.url and keyword_check in ent.url.lower():
                        has_match = True
                        break
            if not has_match and getattr(msg, 'buttons', None):
                for row in msg.buttons:
                    for btn in row:
                        if getattr(btn, 'url', None) and keyword_check in btn.url.lower():
                            has_match = True
                            break

            if not has_match:
                return

            found_urls = extract_links_from_message(msg, target_prefix=target_prefix)
            if not found_urls:
                return

            date_str = msg.date.strftime("%Y-%m-%d %H:%M:%S") if msg.date else datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            entries_to_save = []

            for u in found_urls:
                if u in storage.seen_urls:
                    continue
                entries_to_save.append({
                    "url": u,
                    "chat_id": peer_id,
                    "chat_title": group_title,
                    "message_id": msg.id,
                    "timestamp": date_str,
                    "snippet": text.strip()[:150]
                })

            if entries_to_save:
                saved = await storage.save_extracted_links(entries_to_save)
                for s in saved:
                    console.print(
                        f"[bold yellow][{date_str}][/bold yellow] "
                        f"[bold green]★ LINK BARU DITEMUKAN[/bold green] "
                        f"di [bold white]{group_title}[/bold white]:\n"
                        f"  [cyan]{s['url']}[/cyan]"
                    )
        except Exception as e:
            console.print(f"[bold red]Error pada event listener:[/bold red] {e}")

    try:
        await client.run_until_disconnected()
    except asyncio.CancelledError:
        console.print("[yellow]Live listener dihentikan.[/yellow]")

def select_targets(choice_id: str) -> List[dict]:
    if choice_id == "2" or choice_id == "rizzx":
        return [TARGET_LIST[2]]
    elif choice_id == "3" or choice_id == "annebella":
        return [TARGET_LIST[1]]
    elif choice_id == "4" or choice_id == "firex":
        return [TARGET_LIST[0]]
    return TARGET_LIST

async def run_scraping_workflow(client: TelegramClient, targets_to_run: List[dict], limit: Optional[int] = None):
    existing_urls = storage.load_existing_urls()
    total_scanned = 0
    total_added = 0
    total_dupes = 0

    for item in targets_to_run:
        scanned, added, dupes = await scrape_target(client, item, existing_urls, limit=limit)
        total_scanned += scanned
        total_added += added
        total_dupes += dupes

    final_count = len(storage.seen_urls)
    
    console.print()
    summary_table = Table(box=box.ROUNDED, border_style="cyan", show_header=False)
    summary_table.add_column("Keterangan", style="bold white", width=34)
    summary_table.add_column("Nilai", style="bold cyan", justify="right")

    summary_table.add_row("Total Pesan Dipindai", f"{total_scanned} pesan")
    summary_table.add_row("Link Baru Ditambahkan", f"[bold green]+{total_added}[/bold green]")
    summary_table.add_row("Link Duplikat Diabaikan", f"[yellow]{total_dupes}[/yellow]")
    summary_table.add_row("Total Link Aktif di File", f"[bold green]{final_count} link[/bold green]")
    summary_table.add_row("File Output (TXT)", f"[cyan]{config.OUTPUT_FILE_TXT}[/cyan]")
    summary_table.add_row("File Output (JSON)", f"[cyan]{config.OUTPUT_FILE_JSON}[/cyan]")

    console.print(Panel(summary_table, title="[bold green]Ringkasan Ekstraksi Selesai[/bold green]", border_style="green", expand=False))
    console.print()

def parse_cli_args():
    parser = argparse.ArgumentParser(description="Telegram Panel Link Extractor & Manager")
    parser.add_argument("--mode", choices=["menu", "scrape", "listen", "hybrid", "validate", "generate", "auto-hunter", "scrapling-hunter", "paste-hunter"], default="menu", help="Mode eksekusi")
    parser.add_argument("--target", choices=["all", "firex", "annebella", "rizzx"], default="all", help="Target channel Telegram")
    parser.add_argument("--limit", type=int, default=None, help="Batas maksimal pesan riwayat yang dipindai")
    parser.add_argument("--interval", type=int, default=60, help="Interval jeda antar siklus (detik) untuk auto-hunter")
    parser.add_argument("--pages", type=int, default=None, help="Paksa jumlah halaman riwayat per channel untuk auto-hunter (menimpa dual-tier)")
    parser.add_argument("--fast-pages", type=int, default=2, help="Jumlah halaman riwayat untuk siklus reguler Fast Scan (default: 2)")
    parser.add_argument("--deep-pages", type=int, default=15, help="Jumlah halaman riwayat untuk siklus Deep Crawl (default: 15)")
    parser.add_argument("--deep-interval", type=int, default=360, help="Jalankan Deep Crawl setiap N siklus (default: 360)")
    parser.add_argument("--once", action="store_true", help="Jalankan hanya 1 siklus untuk auto-hunter")
    return parser.parse_args()

async def main():
    args = parse_cli_args()
    existing_urls = storage.load_existing_urls()

    # Headless / CLI Direct execution
    if args.mode != "menu":
        if args.mode == "auto-hunter":
            await auto_hunter.run_autonomous_hunter(
                continuous=not args.once,
                interval_seconds=args.interval,
                fast_pages=args.fast_pages,
                deep_pages=args.deep_pages,
                deep_interval_cycles=args.deep_interval,
                max_pages=args.pages
            )
            return

        if args.mode == "scrapling-hunter":
            import scrapling_hunter
            await scrapling_hunter.run_scrapling_hunter(max_pages_per_channel=args.pages or 5)
            return

        if args.mode == "paste-hunter":
            import scrapling_hunter
            await scrapling_hunter.run_paste_hunter()
            return

        if args.mode == "validate":
            await panel_validator.run_panel_validator_cli(limit=args.limit, non_interactive=True)
            return

        elif args.mode == "generate":
            await panel_generator.run_panel_generator()
            return

        client = await create_telegram_client()
        targets_to_run = select_targets(args.target)

        if args.mode == "scrape":
            await run_scraping_workflow(client, targets_to_run, limit=args.limit)
            await client.disconnect()
        elif args.mode == "listen":
            await start_live_listener(client, targets_to_run)
            await client.disconnect()
        elif args.mode == "hybrid":
            await run_scraping_workflow(client, targets_to_run, limit=args.limit)
            await start_live_listener(client, targets_to_run)
            await client.disconnect()
        return

    # Interactive Menu
    console.clear()
    print_banner(total_saved=len(existing_urls))

    console.print("[bold cyan]PILIH MENU UTAMA:[/bold cyan]")
    console.print("  [bold green]1.[/bold green] [bold]Ekstrak Riwayat Pesan Telegram[/bold] (Scraper Pesan Lama)")
    console.print("  [bold green]2.[/bold green] [bold]Live Listener Telegram[/bold] (Monitoring Pesan Baru Secara Real-Time)")
    console.print("  [bold green]3.[/bold green] [bold]Mode Hybrid[/bold] (Scrape Riwayat Dulu + Lanjut Live Listener)")
    console.print("  [bold green]4.[/bold green] [bold]Buat / Generate Link Web Panel[/bold] (dari File DB/Key atau Manual)")
    console.print("  [bold green]5.[/bold green] [bold]Validasi & Cek Status Panel / Database[/bold] (Health Checker)")
    console.print("  [bold green]6.[/bold green] [bold]Autonomous Web Hunter[/bold] (100% Tanpa Login Telegram / Full Auto-Pilot)")
    console.print("  [bold green]7.[/bold green] [bold]Scrapling & REA Stealth Hunter[/bold] (Reverse Engineering & Full Web Discovery)")
    console.print("  [bold green]8.[/bold green] [bold]Paste & Code Drop Hunter[/bold] (Pastebin, Rentry, GitHub Gists & Telegra.ph)")
    console.print("  [bold red]0.[/bold red] Keluar\n")

    main_choice = Prompt.ask("Pilih opsi menu", choices=["1", "2", "3", "4", "5", "6", "7", "8", "0"], default="7")
    console.print()

    if main_choice == "0":
        console.print("[yellow]Program dihentikan. Sampai jumpa![/yellow]")
        return

    if main_choice == "8":
        import scrapling_hunter
        await scrapling_hunter.run_paste_hunter()
        return

    if main_choice == "7":
        import scrapling_hunter
        await scrapling_hunter.run_scrapling_hunter()
        return

    if main_choice == "6":
        await auto_hunter.run_autonomous_hunter()
        return

    if main_choice == "4":
        await panel_generator.run_panel_generator()
        return

    if main_choice == "5":
        await panel_validator.run_panel_validator_cli()
        return


    # Opsi 1, 2, atau 3 (Membutuhkan TelegramClient)
    client = await create_telegram_client()
    me = await client.get_me()

    console.clear()
    print_banner(account_name=me.first_name, total_saved=len(existing_urls))

    console.print("[bold cyan]Pilih Target Ekstraksi Telegram:[/bold cyan]")
    console.print("  [bold green]1.[/bold green] [bold]Semua 3 Target Sekaligus[/bold] (Firex + AnneBella + RizzxAura) [yellow](Default)[/yellow]")
    console.print("  [bold green]2.[/bold green] Hanya Channel [bold yellow]@RIZZxPANEL[/bold yellow] (rizzxaura.vercel.app)")
    console.print("  [bold green]3.[/bold green] Hanya Channel [bold yellow]@annebellapanel[/bold yellow] (annebellapanel.vercel.app)")
    console.print("  [bold green]4.[/bold green] Hanya Grup [bold yellow]FirexPanel[/bold yellow] (firexpanel.com)\n")

    choice = Prompt.ask("Pilih opsi", choices=["1", "2", "3", "4"], default="1")
    console.print()
    targets_to_run = select_targets(choice)

    if main_choice == "1":
        await run_scraping_workflow(client, targets_to_run)
        await client.disconnect()
    elif main_choice == "2":
        await start_live_listener(client, targets_to_run)
        await client.disconnect()
    elif main_choice == "3":
        await run_scraping_workflow(client, targets_to_run)
        await start_live_listener(client, targets_to_run)
        await client.disconnect()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        console.print("\n[yellow]Proses dihentikan oleh pengguna.[/yellow]")
    except SystemExit as se:
        if se.code not in (0, None):
            console.print(f"\n[yellow]Proses keluar dengan kode: {se.code}[/yellow]")
    except Exception as e:
        console.print(f"\n[bold red]Terjadi kesalahan:[/bold red] {e}")

