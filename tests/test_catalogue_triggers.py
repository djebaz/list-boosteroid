"""Offline contract tests for the issue #37 trigger classifier."""
import unittest

from tools.catalogue_ci import catalogue_mode, xbox_preview_scan
from tools.catalogue_triggers import AUTHORITATIVE_RAW, classify, preview_maintenance_only, test_output_only


class CatalogueTriggerTests(unittest.TestCase):
    def test_xbox_preview_refresh_is_private_and_specific_to_source_changes(self):
        target = ["src-py/refresh_xbox_prices.py"]
        self.assertTrue(xbox_preview_scan(has_pr=True, enabled=True, mode="incremental", paths=target))
        for has_pr, enabled, mode, paths in (
            (False, True, "incremental", target),
            (True, False, "incremental", target),
            (True, True, "html_only", target),
            (True, True, "incremental", ["src-py/html-template/viewer.js"]),
        ):
            self.assertFalse(xbox_preview_scan(has_pr=has_pr, enabled=enabled, mode=mode, paths=paths))
        self.assertTrue(classify(["data/xbox-price-watch/state.json"], pull_request=True).rejected)
        self.assertFalse(classify(["data/xbox-price-watch/state.json"]).build)

    def test_raw_main_upload(self):
        d = classify([AUTHORITATIVE_RAW])
        self.assertTrue(d.build)
        self.assertFalse(d.offline)
        for path in ("src-py/catalogue_model.py", "tests/test_catalogue_html.py",
                     ".github/workflows/build-catalogue.yml"):
            with self.subTest(path=path):
                mixed = classify([AUTHORITATIVE_RAW, path])
                self.assertTrue(mixed.build and mixed.offline)

    def test_mode_tracks_the_authoritative_main_upload_and_keeps_stable_ids(self):
        for event, production, paths, manual, mode in (
            ("push", True, [AUTHORITATIVE_RAW, "README.md"], "", "refresh_prices"),
            ("push", True, ["src-py/catalogue_model.py"], "", "incremental"),
            ("push", True, ["data/output/boosteroid-catalogue.html"], "", "incremental"),
            ("pull_request", False, [AUTHORITATIVE_RAW], "", "incremental"),
            ("schedule", True, [], "", "refresh_prices"),
            ("workflow_dispatch", True, [], "Update catalogue + prices", "refresh_prices"),
            ("workflow_dispatch", False, [], "Update catalogue", "incremental"),
            ("workflow_dispatch", True, [], "refresh_prices", "refresh_prices"),
            ("workflow_dispatch", False, [], "HTML only", "html_only"),
        ):
            with self.subTest(event=event, paths=paths, manual=manual):
                self.assertEqual(catalogue_mode(event, production=production,
                                               paths=paths, manual_mode=manual), mode)
        with self.assertRaisesRegex(ValueError, "only available on main"):
            catalogue_mode("workflow_dispatch", production=False, manual_mode="refresh_prices")

    def test_preview_maintenance_is_only_doc_or_generated_delta(self):
        self.assertTrue(preview_maintenance_only(["README.md", "devdocs/build.md"]))
        self.assertTrue(preview_maintenance_only(["data/output-test/run-provenance.json"]))
        self.assertFalse(preview_maintenance_only(["README.md", "src-py/html-template/viewer.js"]))
        self.assertFalse(preview_maintenance_only([AUTHORITATIVE_RAW]))
        self.assertFalse(preview_maintenance_only([]))

    def test_protected_paths_rejected_even_manually(self):
        for path in ("data/input/boosteroid-catalogue.csv",
                     "data/boosteroid-catalogue-2026-12-15.csv",
                     "data/cache/steam-appdetails/raw/10.json",
                     "data/steam-price-watch/state.json",
                     "data/output/boosteroid-catalogue.html"):
            for draft in (True, False):
                for manual in (True, False):
                    with self.subTest(path=path, draft=draft, manual=manual):
                        d = classify([path, "src-py/catalogue_model.py"],
                                     pull_request=True, draft=draft, manual=manual)
                        self.assertFalse(d.build)
                        self.assertTrue(d.guard)
                        self.assertIn(path, d.rejected)

    def test_draft_preview(self):
        d = classify(["src-py/html-template/viewer.js"], pull_request=True,
                     draft=True)
        self.assertTrue(d.build and d.guard)
        self.assertFalse(d.offline)

    def test_ready_preview(self):
        d = classify(["src-py/catalogue_model.py"], pull_request=True)
        self.assertTrue(d.build and d.offline and d.guard)

    def test_fork(self):
        d = classify(["src-py/catalogue_model.py"], pull_request=True,
                     same_repository=False)
        self.assertFalse(d.build)
        self.assertTrue(d.offline and d.guard)

    def test_non_catalogue_paths(self):
        for path, offline, orion in (
            ("tests/test_catalogue.py", True, False),
            ("src-ext/manifest.json", True, True),
            ("README.md", False, False),
        ):
            d = classify([path], pull_request=True)
            self.assertFalse(d.build)
            self.assertTrue(d.guard)
            self.assertEqual(d.offline, offline)
            self.assertEqual(d.orion, orion)

    def test_generated_main_commit(self):
        d = classify(["data/output-test/boosteroid-catalogue.html",
                      "data/cache/steam-tags/10.json"])
        self.assertFalse(d.build or d.offline or d.orion)

    def test_test_outputs_are_mergeable_and_do_not_trigger_work(self):
        path = "data/output-test/run-provenance.json"
        d = classify([path], pull_request=True)
        self.assertTrue(d.guard)
        self.assertFalse(d.rejected or d.build or d.offline or d.orion)
        self.assertTrue(test_output_only([path]))
        self.assertFalse(test_output_only([path, "src-py/catalogue_model.py"]))
        self.assertFalse(test_output_only([]))
        d = classify([path, "data/output/boosteroid-catalogue.html"], pull_request=True)
        self.assertEqual(d.rejected, ("data/output/boosteroid-catalogue.html",))

    def test_manual_docs_branch(self):
        d = classify(["README.md"], pull_request=True, manual=True)
        self.assertTrue(d.build and d.guard)

    def test_mixed_paths(self):
        d = classify(["src-ext/manifest.json", "src-py/catalogue_model.py"])
        self.assertTrue(d.build and d.offline and d.orion)


if __name__ == "__main__":
    unittest.main()
