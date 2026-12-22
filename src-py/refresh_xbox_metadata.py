"""Refresh a separate, normalized FR/English Xbox metadata cache."""
import argparse
from collections import Counter
import json
from pathlib import Path
import time

from xbox_metadata import normalize, validate_fields, verified_bindings
from xbox_price_history import is_xbox_entry, load_state
from xbox_store import BATCH_SIZE, PRODUCT_URL, STORE_ID, bounded_requests, request_json, title_key

CACHE_RELATIVE = Path("xbox-metadata/state.json")
CACHE_PATH = Path("data/cache") / CACHE_RELATIVE
CONTEXT = {"version": 1, "market": "FR", "language": "en-US"}
MAX_CACHE_BYTES = 48 * 1024 * 1024
TTL = 14 * 86400
EMPTY_TTL = 86400


def load_cache(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_CACHE_BYTES:
        raise ValueError("Expected a bounded, regular Xbox metadata cache")
    return validate_cache(json.loads(path.read_bytes()))


def validate_cache(data):
    if (not isinstance(data, dict) or set(data) != {*CONTEXT, "entries"}
            or any(data[k] != expected for k, expected in CONTEXT.items())
            or not isinstance(data["entries"], dict)):
        raise ValueError("Invalid FR/English Xbox metadata cache")
    for sid, row in data["entries"].items():
        if (not STORE_ID.fullmatch(sid) or not isinstance(row, dict)
                or set(row) != {"store_id", "titles", "fields", "checked_at"}
                or row["store_id"] != sid or type(row["checked_at"]) is not int
                or not 0 < row["checked_at"] <= 253402300799
                or not isinstance(row["titles"], list)
                or any(not isinstance(t, str) or not t or len(t) > 500 for t in row["titles"])
                or not isinstance(row["fields"], dict) or (row["fields"] and not row["titles"])):
            raise ValueError("Invalid cached Xbox metadata entry")
        if row["fields"]:
            validate_fields(row["fields"])
    return data["entries"]


def read_optional_cache(path):
    if not path.exists() and not path.is_symlink():
        return {}
    try:
        return load_cache(path)
    except (OSError, ValueError, RecursionError):
        print("::warning::Ignoring an invalid Xbox metadata cache; continuing without it.")
        return {}


def save_cache(path, entries):
    from generate_catalogue_html import write_if_changed

    data = {**CONTEXT, "entries": entries}
    validate_cache(data)
    content = (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
    if len(content) > MAX_CACHE_BYTES or path.is_symlink():
        raise ValueError("Xbox metadata cache is oversized or not a regular destination")
    write_if_changed(path, content)


def merge_cached_fields(previous, titles, fields):
    if not previous or not {title_key(t) for t in previous["titles"]}.intersection(title_key(t) for t in titles):
        return fields
    return {**previous["fields"], **fields}


def english_products(ids):
    if not 0 < len(ids) <= BATCH_SIZE or not all(STORE_ID.fullmatch(sid) for sid in ids):
        raise ValueError("Expected a bounded batch of verified Xbox product IDs")
    payload = request_json(PRODUCT_URL, {"bigIds": ",".join(ids), "market": "FR",
                           "languages": "en-US", "fieldsTemplate": "Details"}, 15 * 1024 * 1024)
    output = {}
    for product in payload["Products"]:
        sid = product["ProductId"]
        if sid not in ids or sid in output:
            raise ValueError("Unexpected or duplicate Microsoft Store product")
        output[sid] = product
    return output


def xbox_bindings(records, state):
    return verified_bindings([row for row in records if not row["steam_member"] and is_xbox_entry(row)], state)


def refresh(ids, cache, *, now, workers=4, max_batches=25, fetch=english_products):
    """Try missing/stale IDs in order, preserving earlier evidence if unfetched or malformed."""
    due = sorted((sid for sid in set(ids)
                  if sid not in cache or cache[sid]["checked_at"] +
                  (TTL if cache[sid]["fields"] else EMPTY_TTL) <= now),
                 key=lambda sid: (cache.get(sid, {}).get("checked_at", 0), sid))
    selected = due[:max_batches * BATCH_SIZE]
    batches = [tuple(selected[i:i+BATCH_SIZE]) for i in range(0, len(selected), BATCH_SIZE)]
    completed, failures = bounded_requests(batches, fetch, workers)
    counts = Counter()
    for batch, products in completed.items():
        for sid in batch:
            try:
                entry = normalize(products[sid]) if sid in products else None
                if entry and entry["fields"] and entry["titles"]:
                    validate_fields(entry["fields"])
                    titles = sorted({t for t in entry["titles"] if isinstance(t, str) and 0 < len(t) <= 500})
                    if not titles:
                        raise ValueError("Missing normalized Xbox titles")
                    fields = merge_cached_fields(cache.get(sid), titles, entry["fields"])
                    cache[sid] = {"store_id": sid, "titles": titles, "fields": fields, "checked_at": now}
                    counts["updated"] += 1
                    continue
            except (TypeError, ValueError, KeyError, AttributeError):
                counts["invalid"] += 1
                continue
            previous = cache.get(sid)
            if previous and previous["fields"]:
                cache[sid] = dict(previous, checked_at=now - TTL + EMPTY_TTL)
                counts["retained"] += 1
            else:
                cache[sid] = {"store_id": sid, "titles": [], "fields": {}, "checked_at": now}
                counts["empty"] += 1
    return {"verified_ids": len(set(ids)), "due": len(due), "batches_failed": len(failures), **counts}


def main():
    from generate_catalogue_html import load_catalogue

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=Path("data/output"))
    parser.add_argument("--price-state", type=Path, default=Path("data/xbox-price-watch/state.json"))
    parser.add_argument("--cache", type=Path, default=CACHE_PATH)
    args = parser.parse_args()
    if not args.price_state.exists():
        print("Xbox metadata refresh skipped: no verified price-state snapshot.")
        return
    ids = set(xbox_bindings(load_catalogue(args.input_dir), load_state(args.price_state)).values())
    if not ids:
        print("Xbox metadata refresh skipped: no verified PC product identities.")
        return
    cache = read_optional_cache(args.cache)
    cache = {sid: value for sid, value in cache.items() if sid in ids}
    print(json.dumps(refresh(ids, cache, now=int(time.time())), sort_keys=True))
    try:
        save_cache(args.cache, cache)
    except (OSError, ValueError, RecursionError):
        print("::warning::Xbox metadata cache replacement rejected; keeping the previous cache.")


if __name__ == "__main__":
    main()
