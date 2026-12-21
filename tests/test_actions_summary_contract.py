"""Regression coverage for the PR #35 reporting contract using real CSV files."""
import csv
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import actions_summary as report


FULL = "boosteroid-curated.csv"
STEAM = "boosteroid-only_steam_curated.csv"
FIELDS = ["boosteroid_id", "title", "steam_tags", "collected_at"]


def write_csv(path, rows, fields=FIELDS):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";", lineterminator="\n")
        writer.writerow(fields)
        writer.writerows(rows)


class ReportingContractTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        cwd = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, cwd)
        self.temp = self.root / "runner"
        self.temp.mkdir()

    def save(self, path, value):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def render(self, steps, env, renderer="build"):
        with patch.object(report, "TEMP", self.temp), \
             patch.object(report, "STEPS", steps), \
             patch.object(report, "head", return_value="b" * 40), \
             patch.dict(os.environ, env):
            return "\n".join(getattr(report, renderer)())

    def test_exact_delta_ignores_only_timestamp_order_and_line_endings(self):
        before, after = self.root / "before.csv", self.root / "after.csv"
        write_csv(before, [["1", "One", "Action", "old"], ["2", "Old", "", "old"],
                           ["3", "Removed", "", "old"], ["4", "A\r\nB", "", "old"]])
        write_csv(after, [["4", "A\nB", "", "new"], ["2", "New", "", "new"],
                          ["1", "One", "Action", "new"], ["5", "Added", "", "new"]])
        delta = report.catalogue_delta(report.csv_snapshot(before), report.csv_snapshot(after))
        self.assertEqual(delta, {"previous": 4, "current": 4, "added": 1, "updated": 1,
                                 "removed": 1, "unchanged": 2, "net": 0, "schema_changed": False})

    def test_missing_duplicate_malformed_and_schema_changes(self):
        before, after = self.root / "before.csv", self.root / "after.csv"
        write_csv(after, [["1", "One", "", "new"]])
        self.assertIsNone(report.catalogue_delta(report.csv_snapshot(before), report.csv_snapshot(after)))
        write_csv(before, [["1", "One", "", "old"], ["1", "One", "", "old"]])
        self.assertIsNone(report.csv_snapshot(before))
        write_csv(before, [["1", "One", ""]])
        self.assertIsNone(report.csv_snapshot(before))
        write_csv(before, [["1", "One", "", "old"]])
        write_csv(after, [["1", "One", "", "new", "group-a"]], FIELDS + ["game_group_id"])
        delta = report.catalogue_delta(report.csv_snapshot(before), report.csv_snapshot(after))
        self.assertTrue(delta["schema_changed"])
        self.assertEqual(delta["updated"], 1)

    def test_real_production_summary_has_correct_counts_and_pinned_links(self):
        sha = "a" * 40
        previous = [["1", "One", "Action", "old"], ["2", "Old", "", "old"], ["3", "Three", "", "old"]]
        current = [["1", "One", "Action", "new"], ["2", "New", "Adventure", "new"], ["4", "Four", "", "new"]]
        for name in (FULL, STEAM):
            write_csv(self.temp / "catalogue-before" / name, previous)
            write_csv(Path("data/output") / name, current)
        self.save("data/output/run-provenance.json", {"data_commit": sha, "pipeline_commit": sha, "trigger_sha": sha,
                  "input_filename": "input/boosteroid-catalogue.csv", "rows": 3, "unique_ids": 3,
                  "input_sha256": "c" * 64, "files": {FULL: "new"}})
        self.save(self.temp / "catalogue-cache-metrics.json", {"baseline_recorded": True,
                  "curated_baseline": "Main snapshot", "curated_baseline_source": sha, "curated_baseline_run": "123",
                  "previous_output_hashes": {FULL: "old"}, "production_price_summary": {}})
        self.save("data/cache/steam-appdetails/summary.json", {"selection": {"selected_appids": 2, "cached_selected_appids": 2},
                  "success": 2, "api_success_false": [], "request_errors": {}, "missing_appids": [], "elapsed_seconds": 1})
        self.save(self.temp / "catalogue-html-metrics.json", {"html_bytes": 100, "compact_json_bytes": 50})
        steps = {"prepare": {"outcome": "success"}, "collect": {"outcome": "success"},
                 "persist": {"outcome": "success", "outputs": {"commit": sha}},
                 "upload": {"outcome": "success", "outputs": {"artifact-id": "123"}}}
        env = {"SUMMARY_STATUS": "success", "BUILD_PRODUCTION": "true", "BUILD_PR": "0", "BUILD_MODE": "incremental"}
        text = self.render(steps, env)
        for expected in ("| Request errors / rows without App IDs | 0 / 0 |",
                         "| Rows with Steam tags | 2 |", "| Curated columns | 4 |",
                         "| New | 1 | 1 |", "| Updated | 1 | 1 |", "| Removed | 1 | 1 |",
                         "| Unchanged | 1 | 1 |", "| Net change | +0 | +0 |",
                         "| Private output result | Updated |", "Public Pages: eligible for publishing",
                         f"/blob/{sha}/data/output/{FULL}", f"/blob/{sha}/data/input/boosteroid-catalogue.csv",
                         "Outstanding — run refresh_prices"):
            self.assertIn(expected, text)
        self.assertNotIn("| Raw HTML | Unavailable |", text)
        self.assertNotIn("| Rows with Steam tags | Unavailable |", text)
        self.assertNotIn("| Curated columns | Unavailable |", text)
        self.assertNotIn("Published and verified", text)

    def test_failed_prepare_never_reports_stale_tracked_output_as_new(self):
        self.save("data/output/run-provenance.json", {"rows": 999, "pipeline_commit": "a" * 40})
        write_csv(Path("data/output") / FULL, [["1", "Stale", "", "old"]])
        text = self.render({"prepare": {"outcome": "failure"}},
                           {"SUMMARY_STATUS": "failure", "BUILD_PRODUCTION": "true", "BUILD_MODE": "incremental", "BUILD_PR": "0"})
        self.assertNotIn("999", text)
        self.assertIn("No new production output set confirmed", text)
        self.assertIn("Not fully validated", text)
        self.assertIn("Schedule status not confirmed", text)

    def test_public_summary_distinguishes_updated_unchanged_and_live_failure(self):
        sha = "a" * 40
        env = {"SUMMARY_STATUS": "success"}
        base = {"provenance": {"outcome": "success", "outputs": {"decision": "publish"}},
                "fresh": {"outcome": "success", "outputs": {"decision": "publish"}}}
        for result, live, heading in (
            ("updated", "success", "published and verified"),
            ("unchanged", "success", "already current — verified"),
            ("updated", "failure", "public commit pushed — live verification not confirmed")):
            steps = dict(base, push={"outcome": "success", "outputs": {"result": result, "commit": sha}},
                         live={"outcome": live})
            text = self.render(steps, env, "pages")
            self.assertIn(f"Public catalogue — {heading}", text)
            self.assertIn(f"/commit/{sha}", text)
            self.assertEqual("Served HTML matches the validated build artifact" in text, live == "success")

    def test_price_report_leads_with_final_movements_without_combining_causes(self):
        self.save("data/steam-price-watch/summary.json", {
            "status": "complete", "appids": 1641,
            "counts": {"final_price_decreased": 2, "final_price_increased": 2,
                       "promotions_started": 2, "promotions_ended": 1,
                       "base_price_changed": 1, "retained_last_observation": 22,
                       "unchanged": 1300},
        })
        text = "\n".join(report.steam_prices())
        self.assertLess(text.index("4 App IDs"), text.index("| Inventory |"))
        self.assertIn("2 starts · 1 ends · 1 base-price changes (may overlap)", text)
        self.assertIn("1,300 verified unchanged · 22 carried forward", text)

    def test_missing_price_report_does_not_invent_zero_counts(self):
        with patch.dict(os.environ, {"BUILD_PRODUCTION": "true"}):
            text = "\n".join(report.steam_prices())
        self.assertIn("No scan summary was written", text)
        self.assertNotIn("0 priced", text)


if __name__ == "__main__":
    unittest.main()
