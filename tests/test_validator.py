import unittest
from unittest.mock import patch, MagicMock
import urllib.error

from panel_validator import (
    decode_base64_safely,
    extract_payload_from_panel_url,
    parse_panel_credentials,
    check_firebase_endpoint_sync,
    check_panel_url
)

class TestPanelValidator(unittest.TestCase):
    def test_decode_base64_safely(self):
        # Raw base64 with missing padding
        raw = "aHR0cHM6Ly9leGFtcGxlLmNvbXx8fHNlY3JldA"  # without trailing ==
        decoded = decode_base64_safely(raw)
        self.assertIsNotNone(decoded)
        self.assertEqual(decoded, "https://example.com|||secret")

    def test_extract_payload_from_panel_url(self):
        url_s = "https://firexpanel.com/?s=YWJjMTIz"
        t, p = extract_payload_from_panel_url(url_s)
        self.assertEqual(t, "single")
        self.assertEqual(p, "YWJjMTIz")

        url_m = "https://annebellapanel.vercel.app/?m=ZXhhbXBsZQ=="
        t2, p2 = extract_payload_from_panel_url(url_m)
        self.assertEqual(t2, "multi")
        self.assertEqual(p2, "ZXhhbXBsZQ==")

        url_invalid = "https://firexpanel.com/home"
        t3, p3 = extract_payload_from_panel_url(url_invalid)
        self.assertEqual(t3, "unknown")
        self.assertIsNone(p3)

    def test_parse_panel_credentials_single(self):
        # https://test-db.firebaseio.com|||auth123
        # Base64: aHR0cHM6Ly90ZXN0LWRiLmZpcmViYXNlaW8uY29tfHx8YXV0aDEyMw==
        url = "https://firexpanel.com/?s=aHR0cHM6Ly90ZXN0LWRiLmZpcmViYXNlaW8uY29tfHx8YXV0aDEyMw=="
        creds = parse_panel_credentials(url)
        self.assertEqual(len(creds), 1)
        self.assertEqual(creds[0]["db_url"], "https://test-db.firebaseio.com")
        self.assertEqual(creds[0]["auth_key"], "auth123")
        self.assertEqual(creds[0]["type"], "single")

    def test_parse_panel_credentials_multi(self):
        # [{"url":"https://db1.firebaseio.com","key":"k1"},{"url":"https://db2.firebaseio.com","key":"k2"}]
        # Base64: W3sidXJsIjoiaHR0cHM6Ly9kYjEuZmlyZWJhc2Vpby5jb20iLCJrZXkiOiJrMSJ9LHsidXJsIjoiaHR0cHM6Ly9kYjIuZmlyZWJhc2Vpby5jb20iLCJrZXkiOiJrMiJ9XQ==
        url = "https://annebellapanel.vercel.app/?m=W3sidXJsIjoiaHR0cHM6Ly9kYjEuZmlyZWJhc2Vpby5jb20iLCJrZXkiOiJrMSJ9LHsidXJsIjoiaHR0cHM6Ly9kYjIuZmlyZWJhc2Vpby5jb20iLCJrZXkiOiJrMiJ9XQ=="
        creds = parse_panel_credentials(url)
        self.assertEqual(len(creds), 2)
        self.assertEqual(creds[0]["db_url"], "https://db1.firebaseio.com")
        self.assertEqual(creds[0]["auth_key"], "k1")
        self.assertEqual(creds[1]["db_url"], "https://db2.firebaseio.com")
        self.assertEqual(creds[1]["auth_key"], "k2")

    @patch("urllib.request.urlopen")
    def test_check_firebase_endpoint_active(self, mock_urlopen):
        mock_resp = MagicMock()
        mock_resp.status = 200
        mock_resp.__enter__.return_value = mock_resp
        mock_urlopen.return_value = mock_resp

        res = check_firebase_endpoint_sync("https://demo-db.firebaseio.com", "mykey")
        self.assertEqual(res["status"], "ACTIVE")
        self.assertEqual(res["code"], 200)

    @patch("urllib.request.urlopen")
    def test_check_firebase_endpoint_protected(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://demo-db.firebaseio.com/.json",
            code=401,
            msg="Unauthorized",
            hdrs={},
            fp=None
        )

        res = check_firebase_endpoint_sync("https://demo-db.firebaseio.com", "mykey")
        self.assertEqual(res["status"], "PROTECTED")
        self.assertEqual(res["code"], 401)

    @patch("urllib.request.urlopen")
    def test_check_firebase_endpoint_dead(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url="https://demo-db.firebaseio.com/.json",
            code=404,
            msg="Not Found",
            hdrs={},
            fp=None
        )

        res = check_firebase_endpoint_sync("https://demo-db.firebaseio.com", "mykey")
        self.assertEqual(res["status"], "DEAD")
        self.assertEqual(res["code"], 404)

if __name__ == "__main__":
    unittest.main()
