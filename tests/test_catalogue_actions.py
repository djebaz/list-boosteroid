"""Offline tests for production artifact routing and job-summary failure excerpts."""

import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import actions_summary, catalogue_pages


class ProductionArtifactTests(unittest.TestCase):
    pipeline = "1" * 40
    upload = "2" * 40
    before = "3" * 40
    current_data = "4" * 40
    name = "data/boosteroid-catalogue-2026-12-15.csv"
    raw = b"catalogue fixture bytes"
    html = b"HTML fixture bytes"

    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        root = Path(area.name)
        original_dir = Path.cwd()
        os.chdir(root)
        self.addCleanup(os.chdir, original_dir)
        self.output = root / "step-output"
        self.event = root / "event.json"
        self.snapshot = root / "snapshot"
        self.snapshot.mkdir()
        (self.snapshot / "boosteroid-catalogue.html").write_bytes(self.html)
        env = patch.dict(os.environ, GITHUB_EVENT_PATH=str(self.event), GITHUB_OUTPUT=str(self.output), GITHUB_REPOSITORY="djebaz/list-boosteroid")
        env.start()
        self.addCleanup(env.stop)
        self.branch = "catalogue-data"
        self.changed = True
        self.caller = b"trusted caller"
        self.current_bytes = self.raw
        self.newer = False
        self.trigger_event = "push"
        self.manifest_attempt = 1
        for name, effect in {
            "git": self.git,
            "fetch": self.fetch,
            "blob": self.blob,
            "snapshots": self.snapshots,
            "newer_success": lambda _: self.newer,
        }.items():
            override = patch.object(catalogue_pages, name, side_effect=effect)
            override.start()
            self.addCleanup(override.stop)

    def write_fixture(self):
        branch = self.branch
        workflow, path = catalogue_pages.WORKFLOWS[branch]
        head = self.pipeline if branch == "main" else self.upload
        self.event.write_text(json.dumps({"workflow_run": {
            "name": workflow, "path": path, "event": self.trigger_event, "conclusion": "success",
            "head_branch": branch, "head_sha": head, "head_repository": {"full_name": "djebaz/list-boosteroid"},
            "id": 123, "run_attempt": 1,
        }}), encoding="utf-8")
        (self.snapshot / "run-provenance.json").write_text(json.dumps({
            "workflow_run_id": "123", "workflow_run_attempt": self.manifest_attempt,
            "trigger_sha": head, "trigger_ref": f"refs/heads/{branch}", "trigger_event": "push",
            "trigger_before": self.before, "pipeline_commit": self.pipeline, "data_commit": self.upload,
            "input_commit": self.upload, "input_source": "catalogue-data", "input_filename": Path(self.name).name,
            "html_sha256": catalogue_pages.digest(self.html), "input_sha256": catalogue_pages.digest(self.raw),
        }), encoding="utf-8")

    def git(self, *args):
        if args == ("rev-parse", "HEAD"):
            return self.pipeline.encode()
        if args == ("show", f"{self.current_data}:{self.name}"):
            return self.current_bytes
        if args == ("show", f"{self.pipeline}:.github/workflows/enrich-catalogue-upload.yml"):
            return b"trusted caller"
        raise AssertionError(args)

    def fetch(self, ref):
        return self.current_data if ref == "refs/heads/catalogue-data" else ref

    def blob(self, ref, name):
        if ref == self.upload and name == self.name:
            return self.raw
        if ref == self.before and name == self.name:
            return b"previous snapshot" if self.changed else self.raw
        if ref == self.upload and name == ".github/workflows/enrich-catalogue-upload.yml":
            return self.caller
        raise AssertionError((ref, name))

    def snapshots(self, ref, priority):
        if ref == self.current_data:
            yield dt.date(2026, 12, 15), priority, self.name

    def result(self):
        self.write_fixture()
        catalogue_pages.main()
        return self.output.read_text(encoding="utf-8")

    def test_exact_upload_is_eligible(self):
        self.assertIn("decision=publish", self.result())

    def test_main_push_remains_eligible(self):
        self.branch = "main"
        self.assertIn("decision=publish", self.result())

    def test_wrong_attempt_is_rejected(self):
        self.manifest_attempt = 2
        with self.assertRaisesRegex(SystemExit, "does not match"):
            self.result()

    def test_untrusted_caller_is_rejected(self):
        self.caller = b"unexpected workflow"
        with self.assertRaisesRegex(SystemExit, "trusted workflow"):
            self.result()

    def test_unrelated_push_is_skipped(self):
        self.changed = False
        self.assertIn("was not added or changed", self.result())

    def test_private_preview_is_rejected(self):
        self.trigger_event = "workflow_dispatch"
        with self.assertRaisesRegex(SystemExit, "not an eligible"):
            self.result()

    def test_changed_source_is_skipped(self):
        self.current_bytes = b"newer snapshot"
        self.assertIn("A different source snapshot", self.result())

    def test_newer_success_supersedes_a_rerun(self):
        self.newer = True
        self.assertIn("supersedes this one", self.result())


class FailureExcerptTests(unittest.TestCase):
    def test_extracts_a_bounded_failure_without_sensitive_or_raw_lines(self):
        with tempfile.TemporaryDirectory() as area:
            log = Path(area) / "python.log"
            body = """FAIL: test_csv (test_pipeline.OfflineChecks)
  File "/workspace/tests/test_pipeline.py", line 41
AssertionError: catalogue row count increased
AssertionError: Authorization: Bearer credential-value
AssertionError: 1;Example;store;snapshot
"""
            log.write_text(body * 5, encoding="utf-8")
            excerpts = actions_summary.extract_failures(log, "Python suite")
        self.assertEqual(len(excerpts), 3)
        self.assertIn("test_csv", excerpts[0])
        self.assertIn("tests/test_pipeline.py:41", excerpts[0])
        self.assertIn("catalogue row count increased", excerpts[0])
        self.assertNotIn("credential-value", excerpts[0])
        self.assertNotIn("1;Example;store;snapshot", excerpts[0])

    def test_passing_check_does_not_read_failure_excerpt(self):
        with patch.object(actions_summary, "STEPS", {"python": {"outcome": "success"}}), patch.object(
            actions_summary, "extract_failures"
        ) as extract:
            self.assertNotIn("Failed checks excerpt", "\n".join(actions_summary.checks()))
        extract.assert_not_called()


if __name__ == "__main__":
    unittest.main()
