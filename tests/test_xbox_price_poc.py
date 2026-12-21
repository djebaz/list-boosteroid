import csv
from copy import deepcopy
from datetime import UTC, datetime
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from xbox_price_poc import quote, write_report


def product(product_type="Game", kind="Game", sku_type="full"):
    # Marketing can call an add-on a game; the identity fields must win.
    return {
        "ProductType": product_type,
        "ProductKind": kind,
        "Properties": {"PrimaryCategory": "Game"},
        "DisplaySkuAvailabilities": [{
            "Sku": {"SkuType": sku_type, "SkuId": "0010", "Properties": {"IsTrial": False}},
            "Availabilities": [{
                "AvailabilityId": "EXAMPLEOFFER",
                "Actions": ["Purchase", "Browse"],
                "Conditions": {
                    "StartDate": "2026-01-01T00:00:00Z",
                    "EndDate": "2028-01-01T00:00:00Z",
                    "ClientConditions": {"AllowedPlatforms": [{"PlatformName": "Windows.Desktop"}]},
                },
                "OrderManagementData": {
                    "Price": {"CurrencyCode": "EUR", "ListPrice": 5, "MSRP": 10}
                },
            }],
        }],
    }


class XboxPricePocTests(unittest.TestCase):
    def probe(self, record):
        return quote("000000000001", record, datetime(2026, 12, 21, tzinfo=UTC))

    def test_paid_game_still_has_pc_price(self):
        result = self.probe(product())
        self.assertEqual((result["status"], result["price_cents"]), ("quoted", 500))

    def test_paid_add_ons_do_not_supply_a_price(self):
        for kind in ("Durable", "Consumable", "Pass"):
            for product_type in (kind, "Game"):
                with self.subTest(kind=kind, product_type=product_type):
                    result = self.probe(product(product_type, kind))
                    self.assertEqual(result["status"], "not_a_game")
                    self.assertNotIn("price_cents", result)

    def test_trial_sku_cannot_be_quoted_even_if_flag_disagrees(self):
        self.assertEqual(self.probe(product(sku_type="trial"))["status"], "no_public_pc_purchase")

    def test_game_bundle_is_not_mistaken_for_a_durable_add_on(self):
        record = product()
        record["DisplaySkuAvailabilities"][0]["Sku"]["Properties"]["IsBundle"] = True
        self.assertEqual(self.probe(record)["status"], "quoted")

    def test_equal_prices_with_distinct_availability_ids_stay_ambiguous(self):
        record = product()
        offers = record["DisplaySkuAvailabilities"][0]["Availabilities"]
        offers.append(dict(deepcopy(offers[0]), AvailabilityId="OTHEROFFER"))
        result = self.probe(record)
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual({x["availability_id"] for x in result["candidates"]},
                         {"EXAMPLEOFFER", "OTHEROFFER"})
        self.assertNotIn("price_cents", result)

    def test_only_exact_duplicates_collapse(self):
        record = product()
        offers = record["DisplaySkuAvailabilities"][0]["Availabilities"]
        offers.append(deepcopy(offers[0]))
        self.assertEqual(self.probe(record)["status"], "quoted")
        offers[1]["Conditions"]["EndDate"] = "2027-01-01T00:00:00Z"
        self.assertEqual(self.probe(record)["status"], "ambiguous")

    def test_missing_availability_id_is_not_verified(self):
        record = product()
        record["DisplaySkuAvailabilities"][0]["Availabilities"][0].pop("AvailabilityId")
        self.assertEqual(self.probe(record)["status"], "ambiguous")

    def test_interrupted_pair_preserves_json_and_detectably_exposes_new_csv(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            json_path = folder / "test.json"
            csv_path = folder / "test.csv"

            def generation(path):
                return json.loads(path.read_text(encoding="utf-8"))["report_run_id"]

            def csv_row():
                with csv_path.open(encoding="utf-8-sig", newline="") as stream:
                    return next(csv.DictReader(stream, delimiter=";"))

            write_report(folder, "test", {"quotes": [{"title": "Original"}]}, "quotes", ("title",))
            original_id = generation(json_path)
            self.assertEqual(original_id, csv_row()["report_run_id"])
            original_replace = Path.replace

            def interrupted(path, target):
                if target == json_path:
                    raise OSError("simulated failure replacing JSON")
                return original_replace(path, target)

            with patch.object(Path, "replace", interrupted), self.assertRaises(OSError):
                write_report(folder, "test", {"quotes": [{"title": "New"}]}, "quotes", ("title",))
            self.assertEqual(original_id, generation(json_path))
            self.assertEqual(csv_row()["title"], "New")
            self.assertNotEqual(original_id, csv_row()["report_run_id"])
            self.assertEqual(set(folder.iterdir()), {json_path, csv_path})
            write_report(folder, "test", {"quotes": [{"title": "New"}]}, "quotes", ("title",))
            self.assertEqual(generation(json_path), csv_row()["report_run_id"])
