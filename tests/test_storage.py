import os
import json
import asyncio
import tempfile
import unittest
from unittest.mock import patch

import storage
import config

class TestStorage(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.test_txt = os.path.join(self.temp_dir.name, "test_links.txt")
        self.test_json = os.path.join(self.temp_dir.name, "test_links.json")

        self.orig_txt = config.OUTPUT_FILE_TXT
        self.orig_json = config.OUTPUT_FILE_JSON
        self.orig_fmt = config.OUTPUT_FORMAT

        config.OUTPUT_FILE_TXT = self.test_txt
        config.OUTPUT_FILE_JSON = self.test_json
        config.OUTPUT_FORMAT = "both"
        storage.seen_urls.clear()

    def tearDown(self):
        config.OUTPUT_FILE_TXT = self.orig_txt
        config.OUTPUT_FILE_JSON = self.orig_json
        config.OUTPUT_FORMAT = self.orig_fmt
        storage.seen_urls.clear()
        self.temp_dir.cleanup()

    async def test_save_and_load_deduplication(self):
        entries = [
            {
                "url": "https://rizzxaura.vercel.app/?s=222",
                "chat_id": 1,
                "chat_title": "Chat",
                "message_id": 10,
                "timestamp": "2026-10-16 12:00:00",
                "snippet": "text"
            },
            {
                "url": "https://annebellapanel.vercel.app/?s=111",
                "chat_id": 1,
                "chat_title": "Chat",
                "message_id": 11,
                "timestamp": "2026-10-16 12:00:01",
                "snippet": "text"
            }
        ]

        saved = await storage.save_extracted_links(entries)
        self.assertEqual(len(saved), 2)
        self.assertEqual(len(storage.seen_urls), 2)

        # Cek sorting A-Z di TXT file
        with open(self.test_txt, "r", encoding="utf-8") as f:
            lines = [l.strip() for l in f if l.strip()]
        self.assertEqual(lines, [
            "https://annebellapanel.vercel.app/?s=111",
            "https://rizzxaura.vercel.app/?s=222"
        ])

        # Cek JSON file
        with open(self.test_json, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(len(data), 2)

        # Coba simpan duplikat
        dupe_entries = [
            {
                "url": "https://annebellapanel.vercel.app/?s=111",
                "chat_id": 1,
                "chat_title": "Chat",
                "message_id": 12,
                "timestamp": "2026-10-16 12:05:00",
                "snippet": "dupe text"
            }
        ]
        saved_dupes = await storage.save_extracted_links(dupe_entries)
        self.assertEqual(len(saved_dupes), 0)

        # Verifikasi load_existing_urls
        loaded = storage.load_existing_urls()
        self.assertEqual(len(loaded), 2)
        self.assertIn("https://annebellapanel.vercel.app/?s=111", loaded)
        self.assertIn("https://rizzxaura.vercel.app/?s=222", loaded)

if __name__ == "__main__":
    unittest.main()
