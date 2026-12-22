"""Write a private Xbox metadata preview and coverage report under ignored tmp/."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src-py"))

from generate_catalogue_html import build, load_catalogue
from xbox_metadata import normalize, project, select_rows, verified_bindings
from xbox_price_history import load_state, write_json
from xbox_store import BATCH_SIZE, PRODUCT_URL, bounded_requests, request_json


def english_products(ids):
    payload = request_json(PRODUCT_URL, {"bigIds": ",".join(ids), "market": "FR",
                           "languages": "en-US", "fieldsTemplate": "Details"}, 15 * 1024 * 1024)
    output = {}
    for product in payload["Products"]:
        sid = product.get("ProductId")
        if sid not in ids or sid in output:
            raise ValueError("Unexpected or duplicate Microsoft Store product")
        output[sid] = product
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT / "data/output")
    parser.add_argument("--price-state", type=Path, default=ROOT / "data/xbox-price-watch/state.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "tmp/xbox-metadata-pilot")
    parser.add_argument("--limit", type=int, default=20, choices=range(1, 41), metavar="1–40")
    parser.add_argument("--cohort", choices=("xbox-only", "matched"), default="xbox-only")
    parser.add_argument("--fetch", action="store_true", help="Refresh missing cache entries from Microsoft (FR, English)")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if not output.is_relative_to((ROOT / "tmp").resolve()):
        parser.error("The private pilot must write below the repository's ignored tmp/")
    cache_path = output / "cache-v2.json"
    cache_data = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {
        "provider": "microsoft-store", "market": "FR", "language": "en-US", "version": 2, "entries": {}}
    if (cache_data.get("provider"), cache_data.get("market"), cache_data.get("language"),
        cache_data.get("version")) != ("microsoft-store", "FR", "en-US", 2):
        parser.error("Unsupported Microsoft metadata cache")
    cache = cache_data["entries"]
    records = load_catalogue(args.input_dir)
    price_state = load_state(args.price_state)
    selected = select_rows(records, args.limit, matched=args.cohort == "matched")
    groups = {row["game_group_id"] for row in selected if row["game_group_id"]}
    steam_rows = [row for row in records if row["steam_member"] and row["game_group_id"] in groups]
    bindings = verified_bindings(selected, price_state)
    errors = {}
    if args.fetch:
        ids = sorted(set(bindings.values()) - cache.keys())
        batches = [tuple(ids[i:i+BATCH_SIZE]) for i in range(0, len(ids), BATCH_SIZE)]
        fetched, errors = bounded_requests(batches, english_products, workers=4)
        for response in fetched.values():
            for sid, product in response.items():
                if entry := normalize(product):
                    cache[sid] = entry
        write_json(cache_path, cache_data)
    overlay, report = project(selected, bindings, cache, steam_rows=steam_rows)
    report["cohort"] = args.cohort
    report["failed_batches"] = list(errors.values())
    write_json(output / "report.json", report)
    html, _ = build(selected + steam_rows, preview=True, xbox_price_state=price_state, xbox_metadata=overlay)
    (output / "preview.html").write_bytes(html)
    print(json.dumps({"sample": report["sample"], "statuses": report["statuses"],
                      "coverage": report["coverage"], "failed_batches": len(errors)}, indent=2))
    print(output / "preview.html")


if __name__ == "__main__":
    main()
