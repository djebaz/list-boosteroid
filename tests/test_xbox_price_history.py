from copy import deepcopy
from datetime import datetime, UTC, timedelta
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src-py"))
import refresh_xbox_prices as refresh
from xbox_price_history import empty_state, public_history, validate_public_history
from xbox_store import compatible_title, quote


STORE_ID = "9AAAAAAAAAAA"
OTHER_ID = "9BBBBBBBBBBB"
AT = datetime(2026, 12, 21, 21, tzinfo=UTC)


def fixture(name="Example", sid=STORE_ID):
    return {
        "ProductId": sid,
        "ProductType": "Game",
        "ProductKind": "Game",
        "LocalizedProperties": [{"ProductTitle": name, "DeveloperName": "Studio"}],
        "DisplaySkuAvailabilities": [{
            "Sku": {"SkuId": "0010", "SkuType": "full", "Properties": {"IsTrial": False}},
            "Availabilities": [{
                "AvailabilityId": "9CCCCCCCCCCC",
                "Actions": ["Purchase", "Browse"],
                "Conditions": {
                    "StartDate": "2026-01-01T00:00:00Z",
                    "EndDate": "2027-01-01T00:00:00Z",
                    "ClientConditions": {"AllowedPlatforms": [{"PlatformName": "Windows.Desktop"}]},
                },
                "OrderManagementData": {"Price": {"CurrencyCode": "EUR", "ListPrice": 15, "MSRP": 20}},
            }],
        }],
    }


def targets(ids=None, title="Example (Xbox)"):
    return {"42": {"id": "42", "title": title, "title_key": title.split(" (")[0].lower(),
                   "ids": [STORE_ID] if ids is None else ids, "developer": "Studio"}}


def run_refresh(state, product=None, now=AT, index=None, target=None, network_error=None):
    product = product if product is not None else fixture()
    def fetch(ids):
        if network_error:
            raise network_error
        return {sid: product for sid in ids}
    with patch.object(refresh, "products", side_effect=fetch), patch.object(
            refresh, "pc_game_pass", return_value=index or {OTHER_ID}):
        return refresh.refresh(target or targets(), state, now, 2, 0)


class StateAndAdapterTest(unittest.TestCase):
    def test_named_pc_edition_can_be_sold_as_game_and_dlc(self):
        item = fixture("Example Standard Edition (PC)")
        sku = item["DisplaySkuAvailabilities"][0]["Sku"]
        sku["LocalizedProperties"] = [{"SkuTitle": "Example Standard Edition (PC)"}]
        sku["Properties"].update(IsBundle=True, BundledSkus=[
            {"BigId": OTHER_ID, "IsPrimary": True},
            {"BigId": STORE_ID, "IsPrimary": False},
        ])
        self.assertEqual(quote(item, AT, source_title="Example (Xbox)")[0], "accepted")

    def test_console_link_can_discover_a_verified_pc_offer_with_same_title(self):
        linked = fixture()
        linked["DisplaySkuAvailabilities"][0]["Availabilities"][0]["Actions"] = ["Install", "Browse"]
        pc = fixture("Example Standard Edition (PC)", OTHER_ID)
        pc["LocalizedProperties"][0].update(PublisherName="Different publisher label", DeveloperName="Different studio label")
        raw = targets()
        raw["42"]["publisher"] = "Source publisher label"
        state = empty_state()
        def fetch(ids):
            return {sid: {STORE_ID: linked, OTHER_ID: pc}[sid] for sid in ids}
        with patch.object(refresh, "products", side_effect=fetch), patch.object(
                refresh, "pc_game_pass", return_value={OTHER_ID}), patch.object(
                refresh, "search", return_value=[OTHER_ID]):
            report = refresh.refresh(raw, state, AT, 2, 8)
        self.assertEqual(report["counts"]["accepted"], 1)
        self.assertEqual(state["entries"]["42"]["store_id"], OTHER_ID)
        self.assertEqual(state["entries"]["42"]["source_store_id"], STORE_ID)
        row = dict(raw["42"], boosteroid_id="42", launch_platforms="Xbox",
                   store_url=f"https://www.xbox.com/store/game/{STORE_ID}")
        self.assertIn("42", public_history([row], state))
        self.assertEqual(public_history([dict(row, store_url=f"https://www.xbox.com/store/game/{OTHER_ID}")], state), {})

    def test_platform_suffix_and_standard_order(self):
        for name in ("Example (PC)", "Example | Windows 10", "Example - PC Edition",
                     "Example for Windows 11", "Example Windows", "Édition standard Example (Windows)"):
            self.assertTrue(compatible_title("Example (Xbox)", name), name)
        for name in ("Example (Game Preview)", "Example Legacy Edition", "Example II (Windows)",
                     "Example + Other Game (PC)", "Example | Deluxe", "Example (PC) | Bonus"):
            self.assertFalse(compatible_title("Example (Xbox)", name), name)
        self.assertTrue(compatible_title("Example (Xbox)", "Example (Game Preview)", allow_preview=True))

    def test_non_game_offers_and_console_skip(self):
        item = fixture()
        item["ProductKind"] = "Durable"
        self.assertEqual(quote(item, AT)[0], "not_game")
        item["ProductKind"] = "Game"
        offer = item["DisplaySkuAvailabilities"][0]["Availabilities"][0]
        offer["Conditions"]["ClientConditions"]["AllowedPlatforms"][0]["PlatformName"] = "Xbox"
        self.assertEqual(quote(item, AT)[0], "no_purchase")
        offer["Conditions"]["ClientConditions"]["AllowedPlatforms"][0]["PlatformName"] = "Windows.Desktop"
        offer["Actions"] = ["Install", "Browse"]
        self.assertEqual(quote(item, AT)[0], "no_purchase")

    def test_different_availability_and_complex_bundles_are_ambiguous(self):
        item = fixture()
        offers = item["DisplaySkuAvailabilities"][0]["Availabilities"]
        offers.append(deepcopy(offers[0]))
        self.assertEqual(quote(item, AT)[0], "accepted")
        offers[1]["AvailabilityId"] = "9DDDDDDDDDDD"
        self.assertEqual(quote(item, AT)[0], "ambiguous")
        offers.pop()
        props = item["DisplaySkuAvailabilities"][0]["Sku"]["Properties"]
        props.update(IsBundle=True, BundledSkus=[
            {"BigId": OTHER_ID, "IsPrimary": True},
            {"BigId": STORE_ID, "IsPrimary": False},
        ])
        self.assertEqual(quote(item, AT)[0], "ambiguous")
        same = fixture("Example Windows", OTHER_ID)
        different = fixture("Another Game", OTHER_ID)
        self.assertEqual(quote(item, AT, "Example", components={OTHER_ID: same})[0], "accepted")
        self.assertEqual(quote(item, AT, "Example", components={OTHER_ID: different})[0], "ambiguous")
        props["BundledSkus"].pop()
        self.assertEqual(quote(item, AT)[0], "accepted")

    def test_deluxe_sku_on_base_game_is_not_counted(self):
        item = fixture()
        item["DisplaySkuAvailabilities"][0]["Sku"]["LocalizedProperties"] = [
            {"SkuTitle": "Example Deluxe Edition"}
        ]
        self.assertEqual(quote(item, AT, source_title="Example (Xbox)")[0], "no_purchase")

    def test_last_price_kept_on_error_and_unchanged_observations(self):
        state = empty_state()
        report = run_refresh(state)
        self.assertEqual(report["counts"]["accepted"], 1)
        original = state["entries"]["42"]
        report = run_refresh(state, now=AT + timedelta(days=1), network_error=TimeoutError("timeout"))
        self.assertEqual(report["counts"]["retained_on_error"], 1)
        self.assertEqual(state["entries"]["42"], original)
        run_refresh(state, now=AT + timedelta(days=2))
        self.assertEqual(len(state["entries"]["42"]["history"]), 1)
        self.assertEqual(state["entries"]["42"]["verified_at"], int((AT + timedelta(days=2)).timestamp()))

    def test_game_pass_independent_of_paid_preview(self):
        state = empty_state()
        product = fixture("Example (Aperçu)")
        run_refresh(state, product=product, index={OTHER_ID})
        self.assertIs(state["entries"]["42"]["game_pass"], False)
        self.assertEqual(state["entries"]["42"]["history"][0][2], 1500)
        state = empty_state()
        product["DisplaySkuAvailabilities"][0]["Sku"]["Properties"]["IsTrial"] = True
        run_refresh(state, product=product, index={STORE_ID})
        self.assertIs(state["entries"]["42"]["game_pass"], True)
        self.assertEqual(state["entries"]["42"]["history"], [])
        self.assertIsNone(state["entries"]["42"]["verified_at"])

    def test_public_projection_never_exports_another_entry_or_store_id(self):
        state = empty_state()
        run_refresh(state, index={STORE_ID})
        eligible = {"boosteroid_id": "42", "title": "Example (Xbox)", "launch_platforms": "Xbox"}
        projected = public_history([eligible], state)
        self.assertEqual(set(projected["42"]), {"store_id", "game_pass", "verified_at", "history"})
        with self.assertRaises(ValueError):
            validate_public_history(projected, [dict(eligible, launch_platforms="Steam", title="Example (Steam)")])
        with self.assertRaises(ValueError):
            validate_public_history(projected, [dict(eligible, store_url=f"https://www.xbox.com/store/game/{OTHER_ID}")])
        self.assertEqual(public_history([dict(eligible, title="Example 2 (Xbox)")], state), {})

    def test_known_bad_link_cannot_borrow_a_pack_price(self):
        state = empty_state()
        report = run_refresh(state, product=fixture("Example + Example II"))
        self.assertEqual(report["counts"]["missing"], 1)
        self.assertNotIn("42", state["entries"])

    def test_legacy_csv_and_explicit_launch_platform_precedence(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as work:
            path = Path(work) / "catalogue.csv"
            path.write_text("id;title;store_urls;platforms\n42;Example;;Xbox\n", encoding="utf-8")
            self.assertEqual(list(refresh.load_targets(path)), ["42"])
            path.write_text(
                "id;title;store_urls;platforms;launch_platforms\n"
                "42;Example;;Xbox;Steam\n45;Other (Xbox);;Xbox;Xbox\n", encoding="utf-8",
            )
            self.assertEqual(list(refresh.load_targets(path)), ["45"])

    def test_unhydrated_success_after_search_failure_is_not_missing(self):
        state = empty_state()
        raw = {
            "42": {"id": "42", "title": "Example", "title_key": "example", "ids": []},
            "43": {"id": "43", "title": "Second", "title_key": "second", "ids": []},
        }
        def search(title):
            if title == "Second":
                raise TimeoutError("timeout")
            return [STORE_ID]
        with patch.object(refresh, "products", return_value={}) as fetch, patch.object(
                refresh, "pc_game_pass", side_effect=TimeoutError("index")), patch.object(
                refresh, "search", side_effect=search):
            result = refresh.refresh(raw, state, AT, 2, 2)
        fetch.assert_not_called()
        self.assertEqual(result["counts"]["unavailable"], 2)
        self.assertEqual(result["counts"]["unhydrated_candidates"], 1)
        self.assertEqual(result["counts"]["missing"], 0)
