"""Manual, read-only probe for public Microsoft Store PC purchase prices in France."""

from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime
from decimal import Decimal
import json
from pathlib import Path
import re
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CATALOGUE = "https://displaycatalog.mp.microsoft.com/v7.0/products"
SAMPLE = ("9NVR4ZQKNBSB", "9NJ67TQQ51Z0", "9MZ8B96NDG1T", "9NKX70BBCDRN")
LIMIT = 20
MAX_BYTES = 15 * 1024 * 1024
OUTPUT = Path(__file__).resolve().parents[1] / "tmp" / "xbox-price-poc"
CSV_COLUMNS = ("store_id", "title", "status", "market", "currency", "price_cents",
               "regular_cents", "sku_id", "availability_id", "offer_ends_at",
               "zero_eur_candidates", "publisher", "developer", "store_url")


def fetch(ids):
    query = urlencode({"bigIds": ",".join(ids), "market": "FR", "languages": "fr-FR", "fieldsTemplate": "Details"})
    with urlopen(Request(f"{CATALOGUE}?{query}", headers={"Accept": "application/json"}), timeout=15) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Display Catalog response exceeded the probe limit")
    return json.loads(data, parse_float=Decimal)


def cents(value):
    if type(value) not in (int, Decimal):
        return None
    value = Decimal(value)
    if not value.is_finite() or value < 0:
        return None
    amount = value * 100
    return int(amount) if amount == amount.to_integral_value() else None


def active_pc_offer(availability, at):
    if not {"Purchase", "Browse"} <= set(availability.get("Actions", ())):
        return False
    cond = availability.get("Conditions", {})
    platforms = cond.get("ClientConditions", {}).get("AllowedPlatforms", ())
    if not any(item.get("PlatformName") == "Windows.Desktop" for item in platforms):
        return False
    try:
        start = datetime.fromisoformat(cond["StartDate"])
        end = datetime.fromisoformat(cond["EndDate"])
        return start <= at <= end
    except (KeyError, ValueError, TypeError):
        return False


def is_game_product(product):
    """Use product identity, not the broad marketing category 'Game'."""
    return product.get("ProductType") == "Game" and product.get("ProductKind", "Game") == "Game"


def quote(store_id, product, at):
    row = {"store_id": store_id, "market": "FR", "currency": "EUR", "status": "missing_product",
           "store_url": f"https://www.xbox.com/fr-FR/games/store/-/{store_id}"}
    if product is None:
        return row
    localized = next((entry for entry in product.get("LocalizedProperties", ())
                      if entry.get("Language") in ("fr", "fr-FR")), {})
    row.update(title=localized.get("ProductTitle"), publisher=localized.get("PublisherName"),
               developer=localized.get("DeveloperName"))
    if not is_game_product(product):
        return dict(row, status="not_a_game")

    paid, zero = [], 0
    for entry in product.get("DisplaySkuAvailabilities", ()):
        sku = entry["Sku"]
        if (sku.get("SkuType", "full") != "full"
                or sku.get("Properties", {}).get("IsTrial") is not False):
            continue
        for availability in entry.get("Availabilities", ()):
            if not active_pc_offer(availability, at):
                continue
            price = availability.get("OrderManagementData", {}).get("Price", {})
            if price.get("CurrencyCode") != "EUR":
                continue
            current, regular = cents(price.get("ListPrice")), cents(price.get("MSRP"))
            if current == 0:
                zero += 1
            elif current is not None and regular is not None and regular >= current:
                paid.append({"sku_id": sku.get("SkuId"), "availability_id": availability.get("AvailabilityId"),
                             "price_cents": current, "regular_cents": regular,
                             "offer_ends_at": availability["Conditions"]["EndDate"]})

    row["zero_eur_candidates"] = zero
    if not paid:
        return dict(row, status="zero_eur_unverified" if zero else "no_public_pc_purchase")
    # Do not pick the cheapest SKU: distinct prices or SKUs need manual review.
    patterns = {(p["sku_id"], p["price_cents"], p["regular_cents"]) for p in paid}
    if len(patterns) != 1:
        return dict(row, status="ambiguous", candidates=paid)
    return dict(row, status="quoted", **paid[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store_ids", metavar="STORE_ID", nargs="*",
                        help="Up to 20 Store IDs. Omit to run the four-product example.")
    parser.add_argument("--input-json", type=Path, help="Replay a local Display Catalog response offline")
    parser.add_argument("--at", type=datetime.fromisoformat, help="UTC datetime for offline replay")
    args = parser.parse_args()
    ids = list(dict.fromkeys(v.upper() for v in (args.store_ids or SAMPLE)))
    if len(ids) > LIMIT or not all(re.fullmatch(r"[A-Z0-9]{12}", v) for v in ids):
        parser.error("provide up to 20 valid 12-character Microsoft Store IDs")
    if args.at and (not args.input_json or args.at.utcoffset() is None):
        parser.error("--at requires --input-json and an explicit UTC offset")
    at = args.at or datetime.now(UTC)
    try:
        if args.input_json:
            with args.input_json.open(encoding="utf-8") as stream:
                data = json.load(stream, parse_float=Decimal)
        else:
            data = fetch(ids)
        products = {p["ProductId"]: p for p in data["Products"]}
        result = [quote(store_id, products.get(store_id), at) for store_id in ids]
    except (URLError, OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f"Microsoft Store price probe failed: {exc}\n")
    try:
        OUTPUT.mkdir(parents=True, exist_ok=True)
        (OUTPUT / "prices.json").write_text(
            json.dumps({"checked_at": at.isoformat(), "quotes": result}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        with (OUTPUT / "prices.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS, extrasaction="ignore",
                                    delimiter=";", lineterminator="\n")
            writer.writeheader()
            writer.writerows(result)
    except OSError as exc:
        parser.exit(1, f"Could not write POC results: {exc}\n")
    print(f"{sum(row['status'] == 'quoted' for row in result)}/{len(result)} purchase prices verified by the probe")
    print("Results: tmp/xbox-price-poc/prices.csv and tmp/xbox-price-poc/prices.json")


if __name__ == "__main__":
    main()
