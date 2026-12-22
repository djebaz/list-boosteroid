"""Offline regression checks for the catalogue's real Xbox enrichment path."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src-py"))

from generate_catalogue_html import VIEWER_FIELDS, assemble, build, compact_json
from refresh_xbox_metadata import CONTEXT, TTL, load_cache, refresh, xbox_bindings
from validate_catalogue_publish import validate
from xbox_metadata import project
from xbox_price_history import empty_state, write_json

ID = "9ABCDEFGHIJK"
OTHER = "9BBCDEFGHIJK"
NOW = 1764806400


def fixture():
    row = dict.fromkeys(VIEWER_FIELDS, "")
    row.update(boosteroid_id="42", title="Example (Xbox)", steam_member=False, launch_platforms="Xbox",
               store_url=f"https://www.xbox.com/fr-FR/games/store/-/{ID}")
    state = empty_state()
    state["entries"]["42"] = {"store_id": ID, "title_key": "example", "game_pass": True,
                             "verified_at": NOW, "history": [[NOW, 1999, 999, 50, False]]}
    return row, state


def response():
    return {ID: {"ProductId": ID, "ProductType": "Game", "ProductKind": "Game",
                 "LocalizedProperties": [{"Language": "en-us", "ProductTitle": "Example",
                                          "ShortDescription": "Example Xbox description"}],
                 "Properties": {"Categories": ["Racing"]}}}


class XboxMetadataIntegrationTests(unittest.TestCase):
    def test_keeps_cache_on_failure_and_skips_recent_products(self):
        cache = {}
        calls = []

        def fetch(ids):
            calls.append(ids)
            return response()

        self.assertEqual(refresh([ID], cache, now=NOW, fetch=fetch)["updated"], 1)
        self.assertEqual(refresh([ID], cache, now=NOW + 1, fetch=fetch)["due"], 0)
        self.assertEqual(calls, [(ID,)])
        old = deepcopy(cache)

        def unavailable(_):
            raise OSError("Temporary upstream error")

        self.assertEqual(refresh([ID], cache, now=NOW + TTL, fetch=unavailable)["batches_failed"], 1)
        self.assertEqual(cache, old)
        self.assertEqual(refresh([ID], cache, now=NOW + TTL, fetch=lambda _: {})["retained"], 1)
        self.assertEqual(cache[ID]["fields"], old[ID]["fields"])
        self.assertEqual(refresh([ID], cache, now=NOW + TTL + 1, fetch=fetch)["due"], 0)

    def test_production_projects_only_matching_normalized_xbox_data(self):
        row, state = fixture()
        cache = {}
        refresh([ID], cache, now=NOW, fetch=lambda _: response())
        with tempfile.TemporaryDirectory() as area:
            path = Path(area) / "state.json"
            write_json(path, {**CONTEXT, "entries": cache})
            cache = load_cache(path)
            write_json(path, {**CONTEXT, "market": "US", "entries": cache})
            with self.assertRaisesRegex(ValueError, "FR/English"):
                load_cache(path)
        bindings = xbox_bindings([row], state)
        overlay, _ = project([row], bindings, cache)
        self.assertEqual(xbox_bindings([dict(row, launch_platforms="Steam")], state), {})
        self.assertEqual(xbox_bindings([dict(row, title="Example II (Xbox)")], state), {})
        self.assertEqual(project([row], bindings, {ID: dict(cache[ID], titles=["Example Deluxe"])})[0], {})
        document, metrics, encoded = build([row], include_payload=True, xbox_price_state=state,
                                           xbox_metadata=overlay)
        self.assertEqual(metrics["xbox_metadata_entries"], 1)
        self.assertIn(b"Example Xbox description", encoded)
        self.assertNotIn(b"checked_at", encoded)
        validate(document)
        with self.assertRaisesRegex(ValueError, "production catalogue"):
            validate(build([row], preview=True, xbox_price_state=state, xbox_metadata=overlay)[0])
        for bad in ({"42": dict(overlay["42"], store_id=OTHER)},
                    {"42": dict(overlay["42"], fields={"age_rating": "PEGI 99"})},
                    {"42": dict(overlay["42"], fields={"cover_image": "https://example.test/cover"})},
                    {"42": dict(overlay["42"], fields={"audit": "private"})}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                build([row], xbox_price_state=state, xbox_metadata=bad)
        # Reassembling the exact template does not make an unsafe payload publishable.
        import json
        payload = json.loads(encoded)
        payload["xbox_metadata"]["42"]["fields"]["short_description"] = "holder@example.invalid"
        history = {"42": {k: v for k, v in state["entries"]["42"].items() if k != "title_key"}}
        with self.assertRaisesRegex(ValueError, "Possible private data"):
            validate(assemble(compact_json(payload), "{}", compact_json(history)))
