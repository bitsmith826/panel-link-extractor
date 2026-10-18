import unittest
from types import SimpleNamespace
from telethon.tl.types import MessageEntityTextUrl, MessageEntityUrl

from extractor import clean_url, normalize_panel_url, extract_links_from_message

class TestExtractor(unittest.TestCase):
    def test_clean_url_basic(self):
        self.assertEqual(clean_url("  https://firexpanel.com/?s=123  "), "https://firexpanel.com/?s=123")
        self.assertEqual(clean_url("https://firexpanel.com/?s=123..."), "https://firexpanel.com/?s=123")
        self.assertEqual(clean_url("(https://firexpanel.com/?s=123)"), "https://firexpanel.com/?s=123")
        self.assertEqual(clean_url("<https://firexpanel.com/?s=123>"), "https://firexpanel.com/?s=123")

    def test_clean_url_markdown_and_spoilers(self):
        self.assertEqual(clean_url("||https://firexpanel.com/?s=123||"), "https://firexpanel.com/?s=123")
        self.assertEqual(clean_url("**https://annebellapanel.vercel.app/?s=456**"), "https://annebellapanel.vercel.app/?s=456")
        self.assertEqual(clean_url("`https://rizzxaura.vercel.app/?s=789`"), "https://rizzxaura.vercel.app/?s=789")

    def test_normalize_panel_url_firex(self):
        # Valid panel link
        url = "http://www.firexpanel.com/?s=aHR0cHM6Ly9leGFtcGxl"
        normalized = normalize_panel_url(url)
        self.assertEqual(normalized, "https://firexpanel.com/?s=aHR0cHM6Ly9leGFtcGxl")

        # Root homepage should be rejected
        self.assertEqual(normalize_panel_url("https://firexpanel.com"), "")
        self.assertEqual(normalize_panel_url("https://firexpanel.com/"), "")

    def test_normalize_panel_url_annebella(self):
        url = "http://annebellapanel.vercel.app/?m=W3sidXJsIjoiaHR0cHM...=="
        normalized = normalize_panel_url(url)
        self.assertEqual(normalized, "https://annebellapanel.vercel.app/?m=W3sidXJsIjoiaHR0cHM...==")

        self.assertEqual(normalize_panel_url("https://annebellapanel.vercel.app"), "")
        self.assertEqual(normalize_panel_url("https://annebellapanel.vercel.app/"), "")

    def test_normalize_panel_url_rizzxaura(self):
        url = "rizzxaura.vercel.app/?s=W3sidXJsIjoiaHR0cHM="
        normalized = normalize_panel_url(url)
        self.assertEqual(normalized, "https://rizzxaura.vercel.app/?s=W3sidXJsIjoiaHR0cHM=")


        self.assertEqual(normalize_panel_url("https://rizzxaura.vercel.app"), "")
        self.assertEqual(normalize_panel_url("https://rizzxaura.vercel.app/"), "")

    def test_normalize_panel_url_with_target_filter(self):
        url_firex = "https://firexpanel.com/?s=abc"
        url_rizzx = "https://rizzxaura.vercel.app/?s=abc"

        # Matching prefix
        self.assertEqual(normalize_panel_url(url_firex, domain_target="firexpanel.com/"), url_firex)
        # Non-matching prefix
        self.assertEqual(normalize_panel_url(url_rizzx, domain_target="firexpanel.com/"), "")

    def test_extract_links_from_message_text(self):
        msg = SimpleNamespace(
            raw_text="Check this panel: https://firexpanel.com/?s=abc and spoiler: ||https://annebellapanel.vercel.app/?s=def||",
            text="Check this panel: https://firexpanel.com/?s=abc and spoiler: ||https://annebellapanel.vercel.app/?s=def||",
            entities=None,
            buttons=None
        )
        links = extract_links_from_message(msg)
        self.assertEqual(len(links), 2)
        self.assertIn("https://firexpanel.com/?s=abc", links)
        self.assertIn("https://annebellapanel.vercel.app/?s=def", links)

    def test_extract_links_from_message_entities_and_buttons(self):
        btn = SimpleNamespace(url="https://rizzxaura.vercel.app/?s=button_link")
        entity = MessageEntityTextUrl(offset=0, length=4, url="https://firexpanel.com/?s=hyperlink")
        msg = SimpleNamespace(
            raw_text="Test",
            text="Test",
            entities=[entity],
            buttons=[[btn]]
        )
        links = extract_links_from_message(msg)
        self.assertIn("https://firexpanel.com/?s=hyperlink", links)
        self.assertIn("https://rizzxaura.vercel.app/?s=button_link", links)

if __name__ == "__main__":
    unittest.main()
