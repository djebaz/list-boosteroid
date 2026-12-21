import contextlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src-py"))

from generate_catalogue_html import VIEWER_FIELDS, assemble, compact_json
from validate_catalogue_publish import SITE, validate, verify_live


def catalogue(value="", *, preview=False):
    row = [False if name == "steam_member" else "" for name in VIEWER_FIELDS]
    row[VIEWER_FIELDS.index("long_description")] = value
    return {
        "version": 2,
        "preview": preview,
        "fields": list(VIEWER_FIELDS),
        "rows": [row],
    }


def document(payload):
    return assemble(compact_json(payload))


class CataloguePublishTests(unittest.TestCase):
    def test_accepts_production_document(self):
        validate(document(catalogue("A <tag> and a link to https://store.example.com/app/123.")))

    def test_validates_xbox_public_history_and_rejects_mismatched_offer(self):
        payload = catalogue()
        row = payload["rows"][0]
        row[VIEWER_FIELDS.index("boosteroid_id")] = "125"
        row[VIEWER_FIELDS.index("title")] = "Example (Xbox)"
        row[VIEWER_FIELDS.index("store_url")] = "https://www.xbox.com/fr-FR/games/store/-/9N1234567890"
        history = {"125": {
            "store_id": "9N1234567890", "game_pass": True, "verified_at": 1764806400,
            "history": [[1764806400, 1999, 999, 50, False]],
        }}
        validate(assemble(compact_json(payload), "{}", compact_json(history)))
        history["125"]["store_id"] = "9P1234567890"
        with self.assertRaisesRegex(ValueError, "storefront ID"):
            validate(assemble(compact_json(payload), "{}", compact_json(history)))

    def test_refuses_preview_wrong_fields_empty_rows_and_tampered_shell(self):
        preview = document(catalogue(preview=True))
        unknown = catalogue()
        unknown["fields"][0] = "account_id"
        empty = catalogue()
        empty["rows"] = []
        wrong_type = catalogue()
        wrong_type["rows"][0][VIEWER_FIELDS.index("steam_member")] = "true"
        for raw in (preview, document(unknown), document(empty), document(wrong_type),
                    document(catalogue()) + b"<!-- extra file content -->"):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError):
                validate(raw)

    def test_flags_private_markers_without_echoing_input(self):
        for value in ("local%40example.invalid", r"C:\Users\private-user\Downloads",
                      "https://example.invalid/?access_token=hidden", "https://127.0.0.1/example",
                      "-----BEGIN PRIVATE KEY-----", "https://github.com/djebaz/list-boosteroid"):
            with self.subTest(case=value), self.assertRaisesRegex(ValueError, "Possible private data") as raised:
                validate(document(catalogue(value)))
            self.assertNotIn(value, str(raised.exception))

    def test_verify_live_retries_stale_or_unavailable_pages(self):
        class Response:
            status = 200

            def __init__(self, value):
                self.value = value

            def geturl(self):
                return SITE

            def read(self, length):
                return self.value[:length]

        with patch("validate_catalogue_publish.urlopen", side_effect=[
            OSError("not ready"),
            contextlib.nullcontext(Response(b"old")),
            contextlib.nullcontext(Response(b"new")),
        ]) as open_url, patch("validate_catalogue_publish.time.sleep") as sleep:
            self.assertEqual(len(verify_live(b"new", attempts=3)), 64)
        self.assertEqual(open_url.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_verify_live_fails_closed(self):
        with patch("validate_catalogue_publish.urlopen", side_effect=OSError):
            with self.assertRaisesRegex(ValueError, "did not serve"):
                verify_live(b"new", attempts=1)


if __name__ == "__main__":
    unittest.main()
