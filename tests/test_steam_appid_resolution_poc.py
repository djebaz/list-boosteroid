"""Exercise the research-only resolver without a network or metadata cache."""
from argparse import Namespace
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from steam_appid_resolution_poc import (
    STRATEGIES, Steam, api_evidence, compare, decide, discovery, local_decision,
    projected_details, trusted_resolution,
)
from benchmark_steam_appid_resolution import replay
from recover_steam_appids import recover


def target(title, developer="Studio", publisher="Publishing"):
    return {"id": "25", "title": title, "developer": developer, "publisher": publisher}


def details(title, appid="12", product_type="game", developers=("Studio",), publishers=("Publishing",)):
    return {"status": "ok", "appid": appid, "title": title,
            "type": product_type, "developers": list(developers), "publishers": list(publishers)}


class ResolverTest(unittest.TestCase):
    def test_automatic_recovery_reuses_recorded_identity_despite_company_conflict(self):
        root = Path(__file__).resolve().parents[1] / "devdocs/research/steam-appid-resolution"
        capture = json.loads((root / "extended-capture.json").read_text(encoding="utf-8"))
        row = dict(next(t for t in capture["targets"] if t["id"] == "2196"),
                   platforms="steam", store_urls="https://store.steampowered.com/bundle/10")
        api = Steam(30, 12)
        api.searches.update(capture["search"])
        api.details.update(capture["details"])
        registry = {}
        with patch.object(api, "request", side_effect=AssertionError("network in replay")):
            results = recover([row], registry, api)
            self.assertEqual(recover([row], registry, api), {})
        self.assertEqual(registry["2196"]["appid"], "3265250")
        self.assertEqual(results["2196"]["decision"]["status"], "automatic")

    def test_published_benchmark_replays_without_steam(self):
        root = Path(__file__).resolve().parents[1] / "devdocs/research/steam-appid-resolution"
        capture = root / "extended-capture.json"
        refs = root / "extended-references.json"
        local = root / "extended-local-evidence.json"
        expected = json.loads((root / "extended-summary.json").read_text(encoding="utf-8"))
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()):
            output = Path(folder) / "replay.json"
            with patch.object(Steam, "request", side_effect=AssertionError("network in replay")):
                replay(Namespace(capture=capture, references=refs, local=local, output=output))
            parsed = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(parsed["metrics"], expected["metrics"])
        self.assertEqual(parsed["replay_requests"], 0)
        self.assertEqual(len(parsed["evidence"]), 291)
        references = json.loads(refs.read_text(encoding="utf-8"))["rows"]
        holdout = [r["appid"] for r in references.values() if r["stratum"].startswith("holdout_")]
        self.assertEqual(len(set(holdout)), len(holdout))
        targets = json.loads(capture.read_text(encoding="utf-8"))["targets"]
        self.assertTrue(all(set(t) == {"id", "title", "developer", "publisher"} for t in targets))

    def test_strategies_use_same_shared_identity_and_distinct_company_policies(self):
        row = target("Pilot® IV [Steam]")
        candidate = compare(row, "12", "Pilot 4", details("Pilot 4", publishers=("New Publisher",)))
        self.assertEqual(candidate["normalized_target"], candidate["normalized_candidate"])
        self.assertEqual(candidate["companies"]["developer"]["common"], ["studio"])
        self.assertTrue(candidate["companies"]["publisher"]["conflict"])
        self.assertEqual([decide(row, [candidate], s)["status"] for s in STRATEGIES],
                         ["manual_review", "automatic", "automatic"])
        row = target("Pilot IV (Steam)", "", "")
        candidate = compare(row, "12", "Pilot 4", details("Pilot 4"))
        self.assertEqual([decide(row, [candidate], s)["status"] for s in STRATEGIES],
                         ["manual_review", "manual_review", "automatic"])

    def test_near_misses_cannot_win_with_matching_companies(self):
        for source, steam, expected in (
            ("Pilot IV", "Pilot III", "rejected"),
            ("Pilot 2025 Edition", "Pilot 2026 Edition", "rejected"),
            ("Pilot Remastered", "Pilot", "rejected"),
            ("Pilot", "Pilot Definitive Edition", "rejected"),
            ("Pilot The Return", "Pilot", "manual_review"),
            ("Pilot Demo", "Pilot", "manual_review"),
            ("Pilot (Open Beta)", "Pilot", "manual_review"),
            ("Pilot Soundtrack", "Pilot", "manual_review"),
        ):
            with self.subTest(source=source, steam=steam):
                row = target(source + " (Steam)")
                c = compare(row, "12", steam, details(steam))
                self.assertEqual({decide(row, [c], s)["status"] for s in STRATEGIES}, {expected})

    def test_product_kind_redirect_and_ambiguity(self):
        row = target("Pilot")
        for wrong in (details("Pilot", product_type="demo"), details("Pilot", appid="999"),
                      details("Pilot", product_type="dlc"), details("Pilot", product_type="beta")):
            self.assertEqual(decide(row, [compare(row, "12", "Pilot", wrong)], "identity_first")["status"],
                             "rejected")
        good = compare(row, "12", "Pilot", details("Pilot"))
        others = [details("Pilot", "13", publishers=("Different",)),
                  {"status": "steam_unsuccessful"}]
        for other in others:
            pair = [good, compare(row, "13", "Pilot", other)]
            self.assertEqual({decide(row, pair, s)["status"] for s in STRATEGIES}, {"manual_review"})
            self.assertEqual(local_decision(row, pair, "strict")["reason"], "competing_local_appids")
        self.assertEqual(decide(row, [good], "strict", incomplete=True)["status"], "manual_review")

    def test_upstream_wins_and_reviewed_mapping_survives_cold_cache(self):
        row = target("Pilot (Steam)")
        reviewed = {"boosteroid_id": "25", "boosteroid_title": row["title"], "match_status": "verified",
                    "steam_url": "https://store.steampowered.com/app/12/", "steam_app_id": "12",
                    "evidence_urls": "https://store.steampowered.com/app/12/"}
        row["store_urls"] = "https://store.steampowered.com/app/16/"
        self.assertEqual(trusted_resolution(row, reviewed)["appid"], "16")
        row["store_urls"] = "https://example.org/store.steampowered.com/app/16/"
        self.assertEqual(trusted_resolution(row, reviewed)["tier"], "reviewed_mapping")
        self.assertEqual(trusted_resolution(row, dict(reviewed, boosteroid_title="Pilot 2"))["status"],
                         "manual_review")
        self.assertEqual(trusted_resolution(dict(row, title="Next Fest October 2026 (Steam)"))["status"],
                         "not_applicable")

    @patch.object(Steam, "request")
    def test_capture_is_keyless_deduplicated_and_replay_uses_same_responses(self, request):
        request.side_effect = [
            ({"items": [{"type": "bundle", "name": "Pilot", "id": 13},
                        {"type": "app", "name": "Pilot", "id": 12}]}, "ok"),
            ({"12": {"success": True, "data": {"steam_appid": 12, "type": "game", "name": "Pilot",
                                             "developers": ["Studio"], "publishers": ["Publishing"],
                                             "short_description": "not retained"}}}, "ok"),
        ]
        api = Steam(30, 20)
        row = target("Pilot (Steam)")
        terms = discovery(row, api)
        discovery(row, api)
        self.assertEqual(request.call_count, 2)
        self.assertNotIn("short_description", api.details["12"])
        candidates, incomplete = api_evidence(row, terms, api.searches, api.details)
        self.assertFalse(incomplete)
        self.assertEqual(len(candidates), 1)
        self.assertTrue(all(decide(row, candidates, s)["appid"] == "12" for s in STRATEGIES))
        self.assertEqual(projected_details({"12": {"success": False}}, "12"), {"status": "steam_unsuccessful"})
