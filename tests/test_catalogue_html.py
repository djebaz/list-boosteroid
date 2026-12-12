"""Offline catalogue HTML generation and data-contract checks."""

import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src-py"))
import generate_catalogue_html as viewer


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
