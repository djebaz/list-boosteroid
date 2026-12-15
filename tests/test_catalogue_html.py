"""Offline catalogue HTML generation and data-contract checks."""

import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src-py"))
import generate_catalogue_html as viewer
from catalogue_model import SHARED_FIELDS, resolve_games, safe_cover, validate_games


class CatalogueHtmlTests(unittest.TestCase):
    def setUp(self):
        self.fixture = viewer.load_fixture()

    def write_csv(self, directory, filename, records):
        with (directory / filename).open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=viewer.FIELDS, delimiter=";", extrasaction="ignore")
            writer.writeheader()
            writer.writerows(records)

    def test_roundtrip_and_compact_size(self):
        payload = viewer.encode_catalogue(self.fixture, True)
        self.assertEqual(len(payload["entries"]), len(self.fixture))
        for source, row in zip(self.fixture, payload["entries"]):
            self.assertEqual(dict(zip(payload["fields"], row)), {key: source[key] for key in viewer.VIEWER_FIELDS})
        html, metrics = viewer.build(self.fixture, True)
        self.assertGreater(metrics["json_reduction_percent"], 0)
        self.assertEqual(html, viewer.build(self.fixture, True)[0])
        self.assertNotIn(b"@@CATALOGUE_JSON@@", html)

    def test_grouped_metadata_fills_missing_fields_without_copying_offers(self):
        steam = dict.fromkeys(viewer.VIEWER_FIELDS, "")
        steam.update(boosteroid_id="194", title="Example", steam_member=True,
                     game_group_id="example", api_status="ok", steam_appid="10",
                     store_url="https://store.steampowered.com/app/10/",
                     content_type="game", cover_image=(
                         "https://shared.akamai.steamstatic.com/store_item_assets/"
                         "steam/apps/10/abcdef/header_alt_assets_25.jpg?t=123"),
                     release_date="August 2016", dlc_count="0", coming_soon="false",
                     steam_categories="Single-player|Online Co-op", age_rating="PEGI 12",
                     controller_support="full", single_player="true", multiplayer="true",
                     coop="true", pvp="true", local_multiplayer="false",
                     online_multiplayer="true", split_screen="false",
                     price_current="23.59", currency="EUR", availability="true", is_free="false")
        xbox = dict.fromkeys(viewer.VIEWER_FIELDS, "")
        xbox.update(boosteroid_id="1666", title="Example (Xbox)", steam_member=False,
                    game_group_id="example", controller_support="unknown",
                    single_player="false", availability="unknown_not_steam")
        games, metrics = resolve_games([steam, xbox])
        validate_games([steam, xbox], games)
        sources = dict(zip(SHARED_FIELDS, games[0][2]))
        for field in ("release_date", "content_type", "dlc_count", "coming_soon", "steam_categories", "age_rating", "controller_support", "single_player", "multiplayer", "coop", "pvp", "local_multiplayer", "online_multiplayer", "split_screen", "cover_image"):
            self.assertEqual(sources[field], 0, field)
        for field in ("price_current", "currency", "availability", "is_free"):
            self.assertNotIn(field, sources)
        self.assertEqual(metrics["shared_field_retained"]["single_player"], 1)
        self.assertEqual(metrics["shared_field_gains"]["local_multiplayer"], 1)
        self.assertEqual(metrics["shared_field_gains"]["dlc_count"], 1)
        self.assertEqual(xbox["single_player"], "false")
        self.assertEqual(xbox["cover_image"], "")
        self.assertEqual(xbox["price_current"], "")
        self.assertTrue(safe_cover(steam["cover_image"], "10"))
        self.assertFalse(safe_cover(steam["cover_image"], "11"))
        self.assertFalse(safe_cover(steam["cover_image"].replace("header_alt_assets_25", "other_alt_assets_25"), "10"))
        self.assertFalse(safe_cover(steam["cover_image"] + "&extra=1", "10"))

    def test_new_first_sort_option_is_embedded(self):
        html, _ = viewer.build(self.fixture)
        self.assertIn(b'<option value="id" selected>New first</option>', html)
        self.assertIn(b"sort:'id',dir:-1", html)
        self.assertIn(b'New first orders games by descending Boosteroid ID', html)

    def test_script_safe_json(self):
        records = [dict(self.fixture[0], title="</script><script>alert(1)</script>")]
        payload = viewer.compact_json(viewer.encode_catalogue(records))
        self.assertNotIn("<", payload)
        decoded = json.loads(payload)
        self.assertEqual(decoded["entries"][0][decoded["fields"].index("title")], records[0]["title"])

    def test_join_and_reject_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_csv(directory, viewer.FULL_NAME, self.fixture)
            self.write_csv(directory, viewer.STEAM_NAME, [row for row in self.fixture if row["steam_member"]])
            joined = viewer.load_catalogue(directory)
            self.assertEqual(joined, self.fixture)
            steam = [dict(row) for row in self.fixture if row["steam_member"]]
            steam[0]["title"] += " changed"
            self.write_csv(directory, viewer.STEAM_NAME, steam)
            with self.assertRaises(ValueError):
                viewer.load_catalogue(directory)

    def test_duplicate_id_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_csv(directory, viewer.FULL_NAME, [self.fixture[0], self.fixture[0]])
            with self.assertRaises(ValueError):
                viewer.read_curated(directory / viewer.FULL_NAME)

    def test_output_is_atomic_and_unchanged_on_repeat(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "preview.html"
            html, _ = viewer.build(self.fixture, True)
            viewer.write_if_changed(output, html)
            timestamp = output.stat().st_mtime_ns
            viewer.write_if_changed(output, html)
            self.assertEqual(output.read_bytes(), html)
            self.assertEqual(output.stat().st_mtime_ns, timestamp)
            viewer.write_if_changed(output, html + b"\n")
            self.assertEqual(output.read_bytes(), html + b"\n")


if __name__ == "__main__":
    unittest.main()
