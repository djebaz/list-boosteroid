"""Offline contract tests for the issue #37 trigger classifier."""
import unittest

from tools.catalogue_triggers import classify, test_output_only


class CatalogueTriggerTests(unittest.TestCase):
    def test_raw_main_upload(self):
        d = classify(["data/input/boosteroid-catalogue.csv"])
        self.assertTrue(d.build and d.offline)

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
