"""Offline contracts for the unified catalogue publisher and state boundary."""

from datetime import datetime, timezone
import json
import os
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import actions_summary, catalogue_publish as publisher, catalogue_state as state


class StateTests(unittest.TestCase):
    def test_scheduled_refresh_tracks_paris_dst(self):
        for now, expected in (
            ("2026-12-15T12:00:00+00:00", "2026-12-14T20:00:00+00:00"),
            ("2026-07-14T12:00:00+00:00", "2026-07-13T19:00:00+00:00"),
            ("2026-07-13T18:59:00+00:00", "2026-07-09T19:00:00+00:00"),
        ):
            with self.subTest(now=now):
                self.assertEqual(state.latest_scheduled_slot(datetime.fromisoformat(now)).isoformat(), expected)

    def test_failed_or_old_refresh_remains_due(self):
        now = datetime.fromisoformat("2026-12-15T12:00:00+00:00")
        self.assertTrue(state.refresh_outstanding(None, now))
        self.assertTrue(state.refresh_outstanding({"status": "failed"}, now))
        self.assertTrue(state.refresh_outstanding({"status": "complete", "completed_at": "2026-12-14T19:00:00+00:00"}, now))
        self.assertFalse(state.refresh_outstanding({"status": "complete", "completed_at": "2026-12-14T20:02:00+00:00"}, now))

    def test_cache_allowlist_excludes_diagnostics(self):
        with tempfile.TemporaryDirectory() as area:
            source, dest = Path(area) / "source", Path(area) / "dest"
            for rel, value in state.MARKERS.items():
                state.json_write(source / rel, value)
            state.json_write(source / "steam-appdetails/raw/10.json", {"10": {"success": True}})
            state.json_write(source / "steam-appdetails/raw/diagnostics.json", {"ignore": True})
            state.json_write(source / "steam-appdetails/summary.json", {"ignore": True})
            state.json_write(source / "steam-tags/10.json", {"appid": "10", "pairs": [["Action", 5]]})
            state.cache_copy(source, dest)
            actual = {p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()}
            expected = {p.as_posix() for p in state.MARKERS} | {
                "steam-appdetails/raw/10.json", "steam-tags/10.json"
            }
            self.assertEqual(actual, expected)

    def test_cache_rejects_mismatched_appid(self):
        with tempfile.TemporaryDirectory() as area:
            root = Path(area)
            for rel, value in state.MARKERS.items():
                state.json_write(root / rel, value)
            state.json_write(root / "steam-appdetails/raw/10.json", {"11": {"success": True}})
            with self.assertRaisesRegex(ValueError, "Invalid cache entry"):
                list(state.entries(root))

    def test_staged_path_guard_precedes_push(self):
        with patch.object(state, "git", return_value=b"data/output/boosteroid-catalogue.html\0README.md\0"), \
             patch.object(state.subprocess, "run") as push:
            with self.assertRaisesRegex(ValueError, "Unexpected staged path"):
                state.commit_main(".", {"data/output/boosteroid-catalogue.html"}, "test")
            push.assert_not_called()


class GitByteIntegrityTests(unittest.TestCase):
    def test_git_lf_index_matches_canonical_artifact_and_rejects_crlf(self):
        with tempfile.TemporaryDirectory() as area:
            root = Path(area)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            state.git(root, "config", "core.autocrlf", "false")
            (root / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
            relative = "data/output/boosteroid-curated.csv"
            target = root / relative
            target.parent.mkdir(parents=True)
            target.write_bytes(b"\xef\xbb\xbfid;title\n1;Example\n")
            state.git(root, "add", ".gitattributes", relative)
            state.verify_staged_bytes(root, {relative: state.digest(target)})
            target.write_bytes(b"\xef\xbb\xbfid;title\r\n1;Example\r\n")
            state.git(root, "add", relative)
            with self.assertRaisesRegex(ValueError, "Staged file differs from validated bytes"):
                state.verify_staged_bytes(root, {relative: state.digest(target)})


class ProductionArtifactTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        root = Path(area.name)
        original = Path.cwd()
        os.chdir(root)
        self.addCleanup(os.chdir, original)
        self.output = root / "step-output"
        self.event = root / "event.json"
        self.snapshot = root / "snapshot"
        self.saved = root / "pipeline/data/output"
        self.snapshot.mkdir()
        self.saved.mkdir(parents=True)
        self.run = {"id": 123, "run_number": 8, "run_attempt": 1,
                    "head_sha": "1" * 40, "head_branch": "main", "event": "push",
                    "conclusion": "success", "head_repository": {"full_name": publisher.REPOSITORY},
                    "path": publisher.WORKFLOW, "name": "Catalogue incremental (main)"}
        for name in state.OUTPUTS[:-1]:
            (self.snapshot / name).write_bytes(name.encode())
            (self.saved / name).write_bytes(name.encode())
        self.raw = root / "pipeline/data" / state.RAW_PATH
        self.raw.parent.mkdir(parents=True)
        self.raw.write_bytes(b"raw")
        files = {name: state.digest(self.snapshot / name) for name in state.OUTPUTS[:-1]}
        self.meta = {"production": True, "pr": 0, "mode": "incremental",
                     "trigger_ref": "refs/heads/main", "trigger_event": "push",
                     "pipeline_commit": self.run["head_sha"], "workflow_run_id": "123",
                     "workflow_run_number": 8, "workflow_run_attempt": 1,
                     "source_fingerprint": "source", "input_sha256": state.digest(self.raw),
                     "steam_price_state_sha256": None, "files": files,
                     "baseline_csv": {name: files[name] for name in state.PAIR}, "baseline_price": None}
        env = patch.dict(os.environ, GITHUB_EVENT_PATH=str(self.event), GITHUB_OUTPUT=str(self.output),
                         GITHUB_REPOSITORY=publisher.REPOSITORY, PUBLISH_ROUTE="production")
        env.start()
        self.addCleanup(env.stop)
        for name, value in (("current_main", None), ("source_fingerprint", "source")):
            mock = patch.object(publisher, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        mock = patch.object(publisher, "artifacts", return_value=[{"name": "catalogue-123-attempt-1"}])
        mock.start()
        self.addCleanup(mock.stop)

    def result(self, *, persisted=True):
        self.event.write_text(json.dumps({"workflow_run": self.run}))
        state.json_write(self.snapshot / "run-provenance.json", self.meta)
        if persisted:
            state.json_write(self.saved / "run-provenance.json", self.meta)
        publisher.main()
        return self.output.read_text()

    def test_validated_persisted_production_can_publish(self):
        self.assertIn("decision=publish", self.result())

    def test_missing_persistence_cannot_publish(self):
        self.assertIn("decision=skip", self.result(persisted=False))

    def test_newer_persisted_run_supersedes_artifact(self):
        state.json_write(self.saved / "run-provenance.json", {"workflow_run_number": 9})
        self.assertIn("decision=skip", self.result(persisted=False))

    def test_raw_change_blocks_incremental_publication(self):
        self.raw.write_bytes(b"new")
        self.assertIn("decision=skip", self.result())

    def test_raw_change_does_not_block_html_only_publication(self):
        self.run["event"] = "workflow_dispatch"
        self.meta["trigger_event"] = "workflow_dispatch"
        self.meta["mode"] = "html_only"
        self.raw.write_bytes(b"new")
        self.assertIn("decision=publish", self.result())

    def test_changed_persisted_csv_rejects_publication(self):
        (self.saved / state.PAIR[0]).write_bytes(b"wrong")
        with self.assertRaisesRegex(ValueError, "Persisted output differs"):
            self.result()

    def test_wrong_attempt_rejected(self):
        self.meta["workflow_run_attempt"] = 2
        with self.assertRaisesRegex(ValueError, "Wrong run or attempt"):
            self.result()

    def test_preview_cannot_publish(self):
        self.run["head_branch"] = "feature"
        with self.assertRaisesRegex(ValueError, "Ineligible production run"):
            self.result()


class PreviewRoutingTests(unittest.TestCase):
    def test_artifact_download_specifies_repository_outside_checkout(self):
        with tempfile.TemporaryDirectory() as area:
            old = Path.cwd()
            os.chdir(area)
            try:
                with patch.object(publisher, "artifacts", return_value=[{"name": "bundle"}]), \
                     patch.object(publisher.subprocess, "run") as download:
                    with self.assertRaisesRegex(ValueError, "Unexpected output bundle files"):
                        publisher.load_bundle({"id": 123}, "bundle")
                    download.assert_called_once_with(
                        ["gh", "run", "download", "123", "--repo", publisher.REPOSITORY,
                         "--name", "bundle", "--dir", "snapshot"], check=True)
            finally:
                os.chdir(old)

    def test_failed_preview_updates_status_without_branch_write(self):
        with patch.object(publisher, "preview_pr", return_value={"number": 38}), \
             patch.object(publisher, "update_status") as status, \
             patch.object(publisher, "commit_preview") as commit, \
             patch.object(publisher, "emit"):
            publisher.persist_preview({"conclusion": "failure"})
            status.assert_called_once()
            commit.assert_not_called()


    def test_preview_archives_only_outputs_without_advancing_main_or_pr(self):
        with tempfile.TemporaryDirectory() as area:
            root = Path(area)
            checkout = root / "pipeline"
            checkout.mkdir()
            remote = root / "remote.git"

            def git(*args):
                return subprocess.check_output(["git", "-C", str(checkout), *args]).decode().strip()

            git("init", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.invalid")
            (checkout / "README.md").write_text("unchanged", encoding="utf-8")
            git("add", "README.md")
            git("commit", "-m", "base")
            main = git("rev-parse", "HEAD")
            git("checkout", "-b", "feature")
            (checkout / "source.py").write_text("source", encoding="utf-8")
            git("add", "source.py")
            git("commit", "-m", "source")
            head = git("rev-parse", "HEAD")
            git("init", "--bare", str(remote))
            git("remote", "add", "origin", str(remote))
            git("push", "origin", "main", "feature")
            git("checkout", "main")
            snapshot = root / "snapshot"
            snapshot.mkdir()
            for filename in state.OUTPUTS:
                (snapshot / filename).write_bytes(filename.encode())
            meta = {"pr": 38, "production": False, "workflow_run_number": 1, "workflow_run_attempt": 1}
            (snapshot / "run-provenance.json").write_text(json.dumps(meta))
            old = Path.cwd()
            os.chdir(root)
            try:
                with patch.object(publisher, "ROOT", checkout), \
                     patch.object(publisher, "current_main"), \
                     patch.object(publisher, "current_pr", return_value={"head": {"ref": "feature"}}):
                    run = {"head_sha": head, "head_branch": "feature", "id": 123}
                    commit = publisher.commit_preview({"number": 38}, run, meta)
                    self.assertEqual(publisher.commit_preview({"number": 38}, run, meta), commit)
                    next_meta = dict(meta, workflow_run_number=2)
                    (snapshot / "run-provenance.json").write_text(json.dumps(next_meta))
                    next_commit = publisher.commit_preview({"number": 38}, dict(run, id=124), next_meta)
                    with self.assertRaisesRegex(ValueError, "newer preview"):
                        publisher.commit_preview({"number": 38}, run, meta)
            finally:
                os.chdir(old)
            self.assertEqual(git("rev-list", "--parents", "-1", commit), commit)
            self.assertEqual(git("rev-parse", next_commit + "^"), commit)
            self.assertEqual(set(git("ls-tree", "-r", "--name-only", next_commit).splitlines()),
                             {"data/output-test/" + name for name in state.OUTPUTS})
            self.assertEqual(git("ls-remote", "origin", "refs/heads/catalogue-preview/38").split()[0], next_commit)
            self.assertEqual(git("ls-remote", "origin", "refs/heads/feature").split()[0], head)
            self.assertEqual(git("ls-remote", "origin", "refs/heads/main").split()[0], main)
            self.assertEqual(git("rev-parse", "HEAD"), main)

    def test_preview_rejects_main_as_a_source_branch(self):
        with patch.object(publisher, "current_main"), \
             patch.object(publisher, "current_pr", return_value={"head": {"ref": "main"}}), \
             patch.object(publisher.subprocess, "run") as push:
            with self.assertRaisesRegex(ValueError, "Unsafe preview destination"):
                publisher.commit_preview({"number": 38}, {"head_sha": "1" * 40, "head_branch": "main"}, {})
            push.assert_not_called()

    def test_failed_build_keeps_last_successful_links_in_one_bot_comment(self):
        artifact = f"https://github.com/{publisher.REPOSITORY}/actions/runs/123/artifacts/987"
        old = (publisher.MARKER + "\n<!-- run:7:1 -->\n"
               f"<!-- latest-preview -->\n[Previously validated HTML link]({artifact})\n<!-- /latest-preview -->")
        run = {"id": 124, "run_number": 8, "run_attempt": 1, "head_sha": "1" * 40}
        comments = [[{"id": 22, "user": {"login": "github-actions[bot]"}, "body": old},
                     {"id": 23, "user": {"login": "owner"}, "body": old}]]
        with patch.object(publisher, "api", return_value={"state": "open", "head": {"sha": "1" * 40}}), \
             patch.object(publisher.subprocess, "check_output", return_value=json.dumps(comments)), \
             patch.object(publisher.subprocess, "run") as write:
            publisher.update_status({"number": 38}, run, "Build failed")
            command = write.call_args.args[0]
            self.assertIn("PATCH", command)
            self.assertIn(f"repos/{publisher.REPOSITORY}/issues/comments/22", command)
            self.assertIn(f"### Catalogue preview\n\n## [View HTML catalogue]({artifact})", command[-1])
            self.assertIn(f"[Previously validated HTML link]({artifact})", command[-1])
            self.assertIn("Build failed", command[-1])
            write.reset_mock()
            publisher.update_status({"number": 38}, dict(run, run_number=6), "Stale build")
            write.assert_not_called()

    def test_success_reports_preview_on_tested_source_not_archive_commit(self):
        run = {"id": 124, "head_sha": "1" * 40, "conclusion": "success"}
        with patch.object(publisher, "preview_pr", return_value={"number": 38}), \
             patch.object(publisher, "artifacts", return_value=[{"name": "pr-output-38"},
                         {"name": "boosteroid-catalogue.html", "id": 987}]), \
             patch.object(publisher, "load_bundle", return_value={"pr": 38, "production": False}), \
             patch.object(publisher, "commit_preview", return_value="2" * 40), \
             patch.object(publisher, "update_status") as comment, \
             patch.object(publisher, "publish_preview_status") as status, \
             patch.object(publisher, "emit"):
            publisher.persist_preview(run)
            status.assert_called_once_with(run, run["head_sha"])
            self.assertIn(f"/raw/{'2' * 40}/", comment.call_args.kwargs["latest"])
            self.assertIn("/actions/runs/124/artifacts/987", comment.call_args.kwargs["latest"])


class BuildSummaryTests(unittest.TestCase):
    def render(self, steps, env, values=None, renderer="build"):
        values = values or {}
        with patch.object(actions_summary, "STEPS", steps), \
             patch.dict(os.environ, env, clear=False), \
             patch.object(actions_summary, "info", side_effect=lambda path: values.get(Path(path).name, {})), \
             patch.object(actions_summary, "head", return_value="a" * 40):
            return "\n".join(getattr(actions_summary, renderer)())

    def test_preview_reports_cache_coverage_and_individual_download(self):
        text = self.render(
            {"collect": {"outcome": "success"}, "cache_upload": {"outcome": "success"},
             "raw_html": {"outcome": "success", "outputs": {"artifact-id": "123"}}},
            {"SUMMARY_STATUS": "success", "BUILD_PRODUCTION": "false", "BUILD_PR": "39", "BUILD_MODE": "incremental"},
            {"summary.json": {"selection": {"selected_appids": 1602, "cached_selected_appids": 1602},
                              "success": 1600, "api_success_false": ["1", "2"], "request_errors": [], "missing_appids": []},
             "catalogue-cache-metrics.json": {"origin": "PR artifact", "previous_run": "321"},
             "catalogue-html-metrics.json": {"html_bytes": 1048576, "compact_json_bytes": 524288}})
        self.assertIn("1,602 / 100.0%", text)
        self.assertIn("PR artifact", text)
        self.assertIn("Download HTML", text)
        self.assertIn("1.00 MiB", text)
        self.assertIn("Trusted private preview writer", text)
        self.assertNotIn("Production files persisted", text)

    def test_failed_build_does_not_claim_validation_or_publish(self):
        text = self.render(
            {"prepare": {"outcome": "success"}, "collect": {"outcome": "failure"}, "partial": {"outcome": "success"}},
            {"SUMMARY_STATUS": "failure", "BUILD_PRODUCTION": "true", "BUILD_PR": "0", "BUILD_MODE": "refresh_prices"})
        self.assertIn("Failed stage:", text)
        self.assertIn("Not fully validated", text)
        self.assertIn("Refresh intent remains outstanding", text)
        self.assertIn("No eligible publication", text)

    def test_html_only_reports_no_collection(self):
        text = self.render({"collect": {"outcome": "success"}},
                           {"SUMMARY_STATUS": "success", "BUILD_PRODUCTION": "false", "BUILD_PR": "0", "BUILD_MODE": "html_only"})
        self.assertIn("no Steam collection requested", text)
        self.assertIn("Existing curated inputs", text)
        self.assertNotIn("Already cached / coverage", text)

    def test_pages_reports_freshness_skip(self):
        text = self.render(
            {"provenance": {"outcome": "success", "outputs": {"decision": "publish"}},
             "fresh": {"outcome": "success", "outputs": {"decision": "skip", "reason": "Source advanced"}}},
            {"SUMMARY_STATUS": "success"}, renderer="pages")
        self.assertIn("Public catalogue — skipped", text)
        self.assertIn("Source advanced", text)
        self.assertNotIn("published and verified", text)

    def test_preview_reports_committed_snapshot_not_deployment(self):
        sha = "a" * 40
        text = self.render(
            {"preview": {"outcome": "success", "outputs": {"decision": "committed", "pr": "39", "commit": sha}}},
            {"SUMMARY_STATUS": "success"}, renderer="preview")
        self.assertIn(f"/tree/{sha}/data/output-test", text)
        self.assertIn("No public deployment", text)


class OfflineSummaryTests(unittest.TestCase):
    def metrics(self, content):
        with tempfile.TemporaryDirectory() as area:
            path = Path(area) / "offline-python.log"
            path.write_text(content, encoding="utf-8")
            return actions_summary.python_test_metrics(path)

    def test_verbose_results_reconcile_with_totals(self):
        data = self.metrics(
            "test_a (test_pipeline.Smoke) ... ok\n"
            "test_b (test_catalogue_actions.GitTests) ... Switched to a new branch 'feature'\n"
            "noise from git\nok\n"
            "test_c (test_pipeline.Smoke) ... skipped 'fixture missing'\n"
            "test_d (test_pipeline.Smoke) ... FAIL\n"
            "test_e (test_catalogue_actions.GitTests) ... ERROR\n"
            "test_f (test_pipeline.Smoke) ... expected failure\n"
            "test_g (test_pipeline.Smoke) ... unexpected success\n"
            "Ran 7 tests in 0.123s\n"
            "FAILED (failures=1, errors=1, skipped=1, expected failures=1, unexpected successes=1)\n")
        self.assertEqual(data["total"], 7)
        self.assertEqual(data["passed"], 2)
        self.assertEqual(data["failures"], 1)
        self.assertEqual(data["errors"], 1)
        self.assertEqual(data["skipped"], 1)
        self.assertEqual(data["expected"], 1)
        self.assertEqual(data["unexpected"], 1)
        self.assertEqual(data["duration"], 0.123)
        self.assertEqual(data["suites"]["test_pipeline"]["ok"], 1)
        self.assertEqual(data["suites"]["test_catalogue_actions"]["ERROR"], 1)

    def test_incomplete_or_unreconciled_logs_never_invent_pass_counts(self):
        self.assertEqual(self.metrics("test_a (test_pipeline.Smoke) ... ok\n"), {})
        data = self.metrics("test_a (test_pipeline.Smoke) ... ok\nRan 3 tests in 0.200s\nOK\n")
        self.assertEqual(data["total"], 3)
        self.assertIsNone(data["passed"])
        self.assertEqual(data["suites"], {})

    def test_offline_summary_renders_reconciled_counts_and_js_states(self):
        with tempfile.TemporaryDirectory() as area:
            root = Path(area)
            (root / "offline-python.log").write_text(
                "test_a (test_pipeline.Smoke) ... ok\nRan 1 test in 0.004s\nOK\n",
                encoding="utf-8")
            steps = {name: {"outcome": "success"} for name in ("python", "inventory", "viewer")}
            with patch.object(actions_summary, "TEMP", root), \
                 patch.object(actions_summary, "STEPS", steps), \
                 patch.dict(os.environ, {"SUMMARY_STATUS": "success"}):
                result = "\n".join(actions_summary.checks())
        self.assertIn("| Executed | 1 |", result)
        self.assertIn("| Passed | 1 |", result)
        self.assertIn("0.004 s", result)
        self.assertIn("test\\_pipeline", result)
        self.assertIn("| Exporter inventory (Node) | Passed |", result)
        self.assertIn("| Grouped viewer (Node) | Passed |", result)

    def test_routing_explains_draft_skip(self):
        steps = {"paths": {"outcome": "success", "outputs": {
            "offline": "false", "reason": "Draft pull request",
            "changed_count": "3", "protected_count": "0"}}}
        with patch.object(actions_summary, "STEPS", steps):
            text = "\n".join(actions_summary.routing())
        self.assertIn("Full offline suite skipped", text)
        self.assertIn("Draft pull request", text)
        self.assertIn("| Changed paths | 3 |", text)

    def test_guard_summary_distinguishes_rejection_from_status_delivery(self):
        steps = {"checkout": {"outcome": "success"}, "fetch": {"outcome": "success"},
                 "guard": {"outcome": "failure", "outputs": {
                     "changed_count": "4", "protected_count": "1"}},
                 "report": {"outcome": "success"}}
        with patch.object(actions_summary, "STEPS", steps), \
             patch.dict(os.environ, {"SUMMARY_STATUS": "failure"}):
            text = "\n".join(actions_summary.guard())
        self.assertIn("| Rejected production paths | 1 |", text)
        self.assertIn("| Protected-path decision | Failed |", text)
        self.assertIn("| Commit status reported | Passed |", text)
        self.assertIn("does not establish that repository rules require", text)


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


class PreviewCommitStatusTests(unittest.TestCase):
    def test_preview_status_is_scoped_to_the_generated_commit_and_source_run(self):
        source, generated = "a" * 40, "b" * 40
        with patch.object(publisher.subprocess, "run") as call:
            publisher.publish_preview_status({"id": 123, "head_sha": source}, generated)
        args, kwargs = call.call_args
        self.assertIn(f"repos/{publisher.REPOSITORY}/statuses/{generated}", args[0])
        self.assertNotIn(f"repos/{publisher.REPOSITORY}/statuses/{source}", args[0])
        self.assertIn("context=catalogue/preview-saved", args[0])
        self.assertIn(f"target_url=https://github.com/{publisher.REPOSITORY}/actions/runs/123", args[0])
        self.assertTrue(kwargs["check"])

    def test_preview_status_rejects_an_invalid_commit_or_run(self):
        with patch.object(publisher.subprocess, "run") as call:
            with self.assertRaisesRegex(ValueError, "Invalid preview commit"):
                publisher.publish_preview_status({"id": 123}, "feature")
            with self.assertRaisesRegex(ValueError, "Invalid source run ID"):
                publisher.publish_preview_status({"id": "123"}, "a" * 40)
        call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
