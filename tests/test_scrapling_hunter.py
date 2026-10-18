import unittest
from unittest.mock import patch, MagicMock
import base64
import os
import sys

# Ensure project root is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import scrapling_hunter

class TestScraplingHunter(unittest.IsolatedAsyncioTestCase):

    def test_encode_single_url_to_panel(self):
        db_url = "https://my-test-db-default-rtdb.firebaseio.com"
        panel_url = scrapling_hunter.encode_single_url_to_panel(db_url)
        self.assertTrue(panel_url.startswith("https://firexpanel.com/?s="))
        
        # Decode and verify
        b64_part = panel_url.split("?s=")[1]
        decoded = base64.b64decode(b64_part).decode("utf-8")
        self.assertEqual(decoded, f"{db_url}|||{db_url}")

    def test_extract_panels_and_firebases(self):
        sample_html = """
        Check this out:
        <a href="https://firexpanel.com/?s=YWN0aXZlMQ==">Firex 1</a>
        Here is another: https://annebellapanel.vercel.app/?s=YWN0aXZlMg==
        And a direct RTDB: https://new-secret-db-default-rtdb.firebaseio.com/
        Unrelated link: https://google.com/
        """
        extracted = scrapling_hunter.extract_panels_and_firebases(sample_html)
        self.assertEqual(len(extracted), 3)
        self.assertIn("https://firexpanel.com/?s=YWN0aXZlMQ==", extracted)
        self.assertIn("https://annebellapanel.vercel.app/?s=YWN0aXZlMg==", extracted)
        
        # Verify synthesized panel
        synth_found = any("firexpanel.com/?s=" in p and "new-secret-db" in base64.b64decode(p.split("?s=")[1]).decode("utf-8") for p in extracted)
        self.assertTrue(synth_found)

    def test_discover_channels_from_html(self):
        sample_html = """
        Join our secret channel: https://t.me/super_panel_hub
        Another mention: @cool_rtdb_free
        Ignore this: https://t.me/telegram and @admin
        """
        existing = {"existing_channel"}
        discovered = scrapling_hunter.discover_channels_from_html(sample_html, existing)
        self.assertIn("super_panel_hub", discovered)
        self.assertIn("cool_rtdb_free", discovered)
        self.assertNotIn("telegram", discovered)
        self.assertNotIn("admin", discovered)

    @patch("scrapling_hunter.save_monitored_channels")
    @patch("scrapling_hunter.load_monitored_channels")
    @patch("scrapling_hunter.fetch_stealth_html")
    async def test_reverse_engineer_panel_frontends(self, mock_fetch, mock_load, mock_save):
        mock_load.return_value = ["existing_channel"]
        
        # Mock HTML response with script tag and join link
        def fake_fetch(url, timeout=10.0):
            if "firexpanel.com" in url and not url.endswith(".js"):
                return '<html><head><script src="/assets/index-FPfix2025.js"></script></head><body><a href="https://t.me/firex_new_chat">Join</a></body></html>'
            elif url.endswith(".js"):
                return 'console.log("Welcome to t.me/hidden_looters and https://hardcoded-db-default-rtdb.firebaseio.com");'
            return ""

        mock_fetch.side_effect = fake_fetch

        results = await scrapling_hunter.reverse_engineer_panel_frontends()
        self.assertIn("hidden_looters", results["new_channels"])
        self.assertIn("https://hardcoded-db-default-rtdb.firebaseio.com", results["discovered_endpoints"])
        mock_save.assert_called_once()

    def test_convert_to_raw_url(self):
        # Pastebin
        pb = "https://pastebin.com/aB12cD"
        self.assertEqual(scrapling_hunter.convert_to_raw_url(pb), "https://pastebin.com/raw/aB12cD")

        # Rentry
        rentry = "https://rentry.co/panelkeys"
        self.assertEqual(scrapling_hunter.convert_to_raw_url(rentry), "https://rentry.co/panelkeys/raw")

        # GitHub Gist
        gist = "https://gist.github.com/developer/1234567890abcdef"
        self.assertEqual(scrapling_hunter.convert_to_raw_url(gist), "https://gist.githubusercontent.com/developer/1234567890abcdef/raw")

        # Regular website
        reg = "https://telegra.ph/sample-post"
        self.assertEqual(scrapling_hunter.convert_to_raw_url(reg), reg)

    def test_extract_panels_and_firebases_regional_and_variables(self):
        sample_code = """
        const config = {
            databaseURL: "https://my-app-default-rtdb.asia-southeast1.firebasedatabase.app",
            apiKey: "dummy-key"
        };
        FIREBASE_URL = "https://secondary-db-default-rtdb.firebaseio.com"
        """
        extracted = scrapling_hunter.extract_panels_and_firebases(sample_code)
        self.assertEqual(len(extracted), 2)
        # Verify both URLs are synthesized as firexpanel links
        has_regional = any("my-app" in base64.b64decode(p.split("?s=")[1]).decode("utf-8") for p in extracted)
        has_secondary = any("secondary-db" in base64.b64decode(p.split("?s=")[1]).decode("utf-8") for p in extracted)
        self.assertTrue(has_regional)
        self.assertTrue(has_secondary)

    @patch("scrapling_hunter.fetch_stealth_html")
    def test_search_pastes_and_drops(self, mock_fetch):
        fake_yahoo_html = """
        <html>
            <a href="https://search.yahoo.com/r/_ylt=.../RU=https%3a%2f%2fpastebin.com%2fTestCode123/RK=2/...">Link 1</a>
            <a href="https://search.yahoo.com/r/_ylt=.../RU=https%3a%2f%2frentry.co%2frentrycode/RK=2/...">Link 2</a>
            <a href="https://search.yahoo.com/r/_ylt=.../RU=https%3a%2f%2fyahoo.com%2fsomething/RK=2/...">Yahoo Link</a>
        </html>
        """
        mock_fetch.return_value = fake_yahoo_html

        results = scrapling_hunter.search_pastes_and_drops(queries=["test query"])
        self.assertIn("https://pastebin.com/raw/TestCode123", results)
        self.assertIn("https://rentry.co/rentrycode/raw", results)
        self.assertNotIn("https://yahoo.com/something", results)

if __name__ == "__main__":
    unittest.main()
