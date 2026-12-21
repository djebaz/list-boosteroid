from datetime import UTC, datetime
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from xbox_price_poc import quote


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
