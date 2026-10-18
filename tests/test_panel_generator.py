import unittest
from panel_generator import (
    clean_database_url,
    encode_single_panel,
    encode_multi_panel,
    decode_panel_url,
    parse_panels_from_text
)

class TestPanelGenerator(unittest.TestCase):
    def test_clean_database_url(self):
        self.assertEqual(
            clean_database_url("http://test-rtdb.firebaseio.com/"),
            "https://test-rtdb.firebaseio.com"
        )
        self.assertEqual(
            clean_database_url("test-rtdb.firebaseio.com"),
            "https://test-rtdb.firebaseio.com"
        )

    def test_single_panel_round_trip(self):
        db_url = "https://my-demo-db.firebaseio.com"
        key = "auth-secret-12345"
        domain = "https://firexpanel.com"

        encoded = encode_single_panel(db_url, key, domain)
        self.assertTrue(encoded.startswith("https://firexpanel.com/?s="))

        decoded = decode_panel_url(encoded)
        self.assertEqual(len(decoded), 1)
        self.assertEqual(decoded[0][0], db_url)
        self.assertEqual(decoded[0][1], key)

    def test_multi_panel_round_trip(self):
        panels = [
            ("https://db1.firebaseio.com", "key1"),
            ("https://db2.firebaseio.com", "key2")
        ]
        domain = "https://annebellapanel.vercel.app"

        encoded = encode_multi_panel(panels, domain)
        self.assertTrue(encoded.startswith("https://annebellapanel.vercel.app/?m="))

        decoded = decode_panel_url(encoded)
        self.assertEqual(len(decoded), 2)
        self.assertEqual(decoded[0], ("https://db1.firebaseio.com", "key1"))
        self.assertEqual(decoded[1], ("https://db2.firebaseio.com", "key2"))

    def test_parse_panels_from_text_tuple_format(self):
        sample = """
        PANEL_DATA = [
            ("https://alpha-rtdb.firebaseio.com", "secretA"),
            ("https://beta-rtdb.firebaseio.com", "secretB"),
        ]
        """
        parsed = parse_panels_from_text(sample)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0], ("https://alpha-rtdb.firebaseio.com", "secretA"))
        self.assertEqual(parsed[1], ("https://beta-rtdb.firebaseio.com", "secretB"))

    def test_parse_panels_from_text_pipe_and_csv(self):
        sample = """
        https://pipe1.firebaseio.com ||| secret1
        https://csv2.firebaseio.com, secret2
        # comment line should be ignored
        """
        parsed = parse_panels_from_text(sample)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0], ("https://pipe1.firebaseio.com", "secret1"))
        self.assertEqual(parsed[1], ("https://csv2.firebaseio.com", "secret2"))

if __name__ == "__main__":
    unittest.main()
