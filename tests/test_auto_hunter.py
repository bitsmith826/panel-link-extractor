import os
import json
import tempfile
import unittest
import urllib.error
from unittest.mock import patch, MagicMock

import auto_hunter

class TestAutoHunter(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.channels_file = os.path.join(self.temp_dir.name, "monitored_channels.json")
        self.duolingo_file = os.path.join(self.temp_dir.name, "panels.mjs")
        self.gemini_file = os.path.join(self.temp_dir.name, "panels.txt")
        self.status_file = os.path.join(self.temp_dir.name, "hunter_status.json")

        # Backup paths
        self.orig_channels_file = auto_hunter.MONITORED_CHANNELS_FILE
        self.orig_duo_path = auto_hunter.DUOLINGO_MJS_PATH
        self.orig_jio_path = auto_hunter.GEMINI_JIO_TXT_PATH
        self.orig_status_file = auto_hunter.HUNTER_STATUS_FILE

        auto_hunter.MONITORED_CHANNELS_FILE = self.channels_file
        auto_hunter.DUOLINGO_MJS_PATH = self.duolingo_file
        auto_hunter.GEMINI_JIO_TXT_PATH = self.gemini_file
        auto_hunter.HUNTER_STATUS_FILE = self.status_file

    def tearDown(self):
        auto_hunter.MONITORED_CHANNELS_FILE = self.orig_channels_file
        auto_hunter.DUOLINGO_MJS_PATH = self.orig_duo_path
        auto_hunter.GEMINI_JIO_TXT_PATH = self.orig_jio_path
        auto_hunter.HUNTER_STATUS_FILE = self.orig_status_file
        self.temp_dir.cleanup()

    def test_load_and_save_monitored_channels(self):
        # 1. Non-existent file should return default seed channels
        defaults = auto_hunter.load_monitored_channels()
        self.assertEqual(defaults, auto_hunter.DEFAULT_SEED_CHANNELS)

        # 2. Save channels with duplicates, spaces, and '@' symbols
        to_save = ["@annebellapanel", "RIZZxPANEL", " @firexpanel ", "new_panel_ch", "annebellapanel"]
        auto_hunter.save_monitored_channels(to_save)

        self.assertTrue(os.path.exists(self.channels_file))

        # 3. Load back and verify deduplication and clean names
        loaded = auto_hunter.load_monitored_channels()
        expected = sorted(["annebellapanel", "RIZZxPANEL", "firexpanel", "new_panel_ch"])
        self.assertEqual(loaded, expected)

    def test_extract_panels_from_html(self):
        sample_html = """
        <div class="tgme_widget_message_text">
            Check out this panel:
            <a href="https://annebellapanel.vercel.app/?m=W3sidXJsIjoiaHR0cHM6Ly9leGFtcGxlMS5jb20ifV0=">Click Here</a>
            Also raw text: https://firexpanel.com/?s=aHR0cHM6Ly9leGFtcGxlMi5jb20=
            And another one: href='https://rizzxaura.vercel.app/?s=aHR0cHM6Ly9leGFtcGxlMy5jb20='
            Ignored link: <a href="https://google.com">Google</a>
        </div>
        """
        extracted = auto_hunter.extract_panels_from_html(sample_html)
        self.assertEqual(len(extracted), 3)
        self.assertTrue(any("annebellapanel" in u for u in extracted))
        self.assertTrue(any("firexpanel" in u for u in extracted))
        self.assertTrue(any("rizzxaura" in u for u in extracted))
        self.assertFalse(any("google.com" in u for u in extracted))

    def test_discover_new_channels_from_html(self):
        sample_html = """
        <div class="tgme_widget_message_forwarded_from">
            Forwarded from <a href="https://t.me/SuperPanelHub">SuperPanelHub</a>
            Forwarded from <a href="https://t.me/CryptoNews">CryptoNews</a>
        </div>
        <div class="tgme_widget_message_text">
            Join @aura_rtdb_free for more updates!
            Ignore @telegram and @admin
            Already known: @annebellapanel
        </div>
        """
        existing = {"annebellapanel", "firexpanel"}
        discovered = auto_hunter.discover_new_channels_from_html(sample_html, existing)

        # SuperPanelHub has 'panel' in its name -> should be discovered
        self.assertIn("SuperPanelHub", discovered)
        # aura_rtdb_free has 'rtdb' in its name -> should be discovered
        self.assertIn("aura_rtdb_free", discovered)
        # CryptoNews does not match panel keywords -> should NOT be discovered
        self.assertNotIn("CryptoNews", discovered)
        # Already known annebellapanel should NOT be discovered
        self.assertNotIn("annebellapanel", discovered)
        # System names like telegram / admin should NOT be discovered
        self.assertNotIn("telegram", discovered)
        self.assertNotIn("admin", discovered)

    async def test_sync_link_to_external_projects(self):
        # Setup mock duolingo panels.mjs
        initial_mjs = """// Total: 2 panels
export const panels = [
  "https://firexpanel.com/?s=111",
  "https://firexpanel.com/?s=222"
];
"""
        with open(self.duolingo_file, "w", encoding="utf-8") as f:
            f.write(initial_mjs)

        # Setup mock gemini panels.txt
        initial_txt = "https://firexpanel.com/?s=111\nhttps://firexpanel.com/?s=222\n"
        with open(self.gemini_file, "w", encoding="utf-8") as f:
            f.write(initial_txt)

        new_url = "https://annebellapanel.vercel.app/?m=333"

        # 1. First sync -> both should update
        res = await auto_hunter.sync_link_to_external_projects(new_url)
        self.assertTrue(res["duolingo"])
        self.assertTrue(res["gemini_jio"])

        with open(self.duolingo_file, "r", encoding="utf-8") as f:
            updated_mjs = f.read()
        self.assertIn(new_url, updated_mjs)
        self.assertIn("Total: 3 panels", updated_mjs)

        with open(self.gemini_file, "r", encoding="utf-8") as f:
            updated_txt = f.read()
        self.assertIn(new_url, updated_txt)

        # 2. Second sync with same url -> should NOT duplicate
        res2 = await auto_hunter.sync_link_to_external_projects(new_url)
        self.assertFalse(res2["duolingo"])
        self.assertFalse(res2["gemini_jio"])

    @patch("auto_hunter.fetch_channel_preview_html")
    @patch("panel_validator.check_panel_url")
    @patch("storage.save_extracted_links")
    async def test_scan_channel_once(self, mock_save, mock_validator, mock_fetch):
        mock_fetch.return_value = """
        <a href="https://firexpanel.com/?s=YWN0aXZlMQ==">Active Panel</a>
        <a href="https://firexpanel.com/?s=ZGVhZDE=">Dead Panel</a>
        Forwarded from <a href="https://t.me/NewDiscoveryPanel">NewDiscoveryPanel</a>
        """

        # Mock health check
        async def mock_check(url, timeout=5.0):
            if "YWN0aXZlMQ==" in url:
                return {"overall_status": "ACTIVE", "active_count": 1, "protected_count": 0, "dead_count": 0}
            return {"overall_status": "DEAD", "active_count": 0, "protected_count": 0, "dead_count": 1}

        mock_validator.side_effect = mock_check
        mock_save.return_value = [{"url": "https://firexpanel.com/?s=YWN0aXZlMQ=="}]

        existing_urls = set()
        res = await auto_hunter.scan_channel_once("testchannel", existing_urls, auto_discover=True)

        self.assertEqual(res["channel"], "testchannel")
        self.assertEqual(res["panels_found"], 2)
        self.assertEqual(res["new_active"], 1)
        self.assertIn("NewDiscoveryPanel", res["discovered_channels"])
        self.assertIn("https://firexpanel.com/?s=YWN0aXZlMQ==", existing_urls)

    def test_write_daemon_heartbeat(self):
        status_data = auto_hunter.write_daemon_heartbeat(
            status="RUNNING",
            started_at="2026-10-17 21:00:00",
            cycles_completed=5,
            uptime_seconds=300,
            total_active_panels=281,
            new_panels_session=2,
            monitored_channels_count=9,
            last_captured_panel="https://firexpanel.com/?s=123",
            current_mode="fast"
        )

        self.assertEqual(status_data["status"], "RUNNING")
        self.assertEqual(status_data["cycles_completed"], 5)
        self.assertEqual(status_data["total_active_panels"], 281)
        self.assertTrue(os.path.exists(auto_hunter.HUNTER_STATUS_FILE))

        with open(auto_hunter.HUNTER_STATUS_FILE, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        self.assertEqual(loaded["status"], "RUNNING")
        self.assertEqual(loaded["current_scan_mode"], "fast")

    @patch("time.sleep")
    @patch("urllib.request.urlopen")
    def test_fetch_channel_preview_html_retry_and_backoff(self, mock_urlopen, mock_sleep):
        # Percobaan 1: 429 Rate limit, Percobaan 2: 200 OK
        resp_mock = MagicMock()
        resp_mock.status = 200
        resp_mock.read.return_value = b"<html>OK Content</html>"
        resp_mock.__enter__.return_value = resp_mock

        err_429 = urllib.error.HTTPError("http://example.com", 429, "Too Many Requests", {}, None)
        mock_urlopen.side_effect = [err_429, resp_mock]

        html = auto_hunter.fetch_channel_preview_html("testchannel", max_retries=2)
        self.assertIsNotNone(html)
        self.assertIn("OK Content", html)
        self.assertEqual(mock_urlopen.call_count, 2)
        mock_sleep.assert_called_with(5)

    @patch("urllib.request.urlopen")
    def test_fetch_channel_preview_html_404(self, mock_urlopen):
        err_404 = urllib.error.HTTPError("http://example.com", 404, "Not Found", {}, None)
        mock_urlopen.side_effect = err_404

        html = auto_hunter.fetch_channel_preview_html("nonexistent_channel", max_retries=3)
        self.assertIsNone(html)
        # 404 should not retry
        self.assertEqual(mock_urlopen.call_count, 1)

if __name__ == "__main__":
    unittest.main()

