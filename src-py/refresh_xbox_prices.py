"""Refresh verified France/EUR Xbox PC purchase prices in a local/private run."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, UTC
from pathlib import Path
import sys

from xbox_price_history import (ENTRY_ID, empty_state, is_xbox_entry, load_state,
                                record_observation, write_json)
from xbox_store import (BATCH_SIZE, bounded_requests, bundle_component_ids, direct_ids,
                        matches_product, pc_game_pass,
                        products, quote, search, title_key)


def load_targets(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, delimiter=";", strict=True)
        if not {"id", "title", "store_urls", "platforms"} <= set(rows.fieldnames or ()):
            raise ValueError("Expected the raw Boosteroid CSV fields for Xbox prices")
        result = {}
        for row in rows:
            if any(row[key] is None for key in ("id", "title", "platforms", "store_urls")):
                raise ValueError("Incomplete raw Xbox catalogue record")
            if not is_xbox_entry(row):
                continue
            bid = row["id"]
            identity = title_key(row["title"])
            if not ENTRY_ID.fullmatch(bid) or not identity or bid in result:
                raise ValueError("Missing or repeated Boosteroid Xbox game identity")
            result[bid] = {**row, "title_key": identity, "ids": direct_ids(row["store_urls"])}
    if not result:
        raise ValueError("No Xbox entries found in the Boosteroid CSV")
    return result


def batch_ids(ids):
    ids = sorted(set(ids))
    return [tuple(ids[i:i+BATCH_SIZE]) for i in range(0, len(ids), BATCH_SIZE)]


def lookup_products(ids, workers, cache, errors, label):
    requested = set(ids) - cache.keys()
    done, failed = bounded_requests(batch_ids(requested), products, workers)
    for batch, response in done.items():
        cache.update({sid: response.get(sid) for sid in batch})
    for index, (_, message) in enumerate(sorted(failed.items())):
        errors[f"{label}:{index + 1}"] = message


def valid_previous(entry, target):
    return entry is not None and entry["title_key"] == target["title_key"] and (
        not target["ids"] or (entry.get("source_store_id") or entry["store_id"]) in target["ids"]
    )


def choose_offer(target, ids, cache, index, now, discovered=False, incomplete=False):
    """Price and subscription have separate evidence and verification decisions."""
    if not ids:
        return ("unavailable" if incomplete else "missing"), None, None, None
    if incomplete or any(sid not in cache for sid in ids):
        return "unavailable", None, None, None
    paid, ambiguous, entitlement = [], [], []
    for sid in ids:
        product = cache[sid]
        if product is None:
            continue
        if matches_product(target, product, discovered, allow_preview=True):
            entitlement.append(sid)
        if not matches_product(target, product, discovered):
            continue
        status, amounts = quote(product, now, source_title=target["title"], components=cache,
                                linked=not discovered and sid in target["ids"])
        if status == "accepted":
            paid.append((sid, amounts))
        elif status == "ambiguous":
            ambiguous.append(sid)
    def pass_status(sid):
        return None if index is None else sid in index
    if not ambiguous and len(paid) == 1:
        sid, amounts = paid[0]
        return "accepted", sid, pass_status(sid), amounts
    status = "ambiguous" if ambiguous or len(paid) > 1 else "missing"
    if len(entitlement) == 1:
        sid = entitlement[0]
        return status, sid, pass_status(sid), None
    return status, None, None, None


def refresh(targets, state, now, workers, max_searches, *, checkpoint=lambda state: None):
    errors, cache, rows, counts = {}, {}, [], Counter()
    try:
        index = pc_game_pass()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        index = None
        errors["game_pass_index"] = f"{type(exc).__name__}: {exc}"

    entries = state["entries"]
    saved_ids = {}
    discovery = []
    known_fallback = {}
    for bid, target in targets.items():
        previous = entries.get(bid)
        if not valid_previous(previous, target):
            previous = None
            entries.pop(bid, None)
        if target["ids"]:
            saved_ids[bid] = target["ids"] + (
                [previous["store_id"]] if previous and previous.get("source_store_id") else []
            )
        elif previous and previous["history"]:
            saved_ids[bid] = [previous["store_id"]]
        else:
            discovery.append((bid, target))
    def lookup_offers(ids, label):
        ids = set(ids)
        lookup_products(ids, workers, cache, errors, label)
        components = {child for sid in ids if cache.get(sid) is not None
                      for child in bundle_component_ids(cache[sid], now)}
        lookup_products(components, workers, cache, errors, f"{label}_components")

    lookup_offers((sid for ids in saved_ids.values() for sid in ids), "known_products")

    def record(bid, target, result):
        status, sid, membership, amounts = result
        previous = entries.get(bid)
        if amounts is not None or previous and (
                sid is None or sid == previous["store_id"] or previous["history"]):
            if amounts is None:
                sid = previous["store_id"]
                membership = sid in index if index is not None else None
            anchor = target["ids"][0] if target["ids"] and sid not in target["ids"] else None
            entries[bid] = record_observation(
                previous, target["title_key"], sid, membership, int(now.timestamp()), amounts,
                source_store_id=anchor,
            )
        elif sid and membership is not None:
            anchor = target["ids"][0] if target["ids"] and sid not in target["ids"] else None
            entries[bid] = record_observation(
                previous, target["title_key"], sid, membership, int(now.timestamp()), None,
                source_store_id=anchor,
            )
        carried = bool(amounts is None and previous and previous["history"])
        counts[status] += 1
        if carried:
            counts["retained_last_price"] += 1
        if carried and status == "unavailable":
            counts["retained_on_error"] += 1
        rows.append({"boosteroid_id": bid, "status": status, "store_id": sid,
                     "last_price_retained": carried})

    for bid, ids in saved_ids.items():
        target = targets[bid]
        direct = target["ids"]
        result = choose_offer(target, direct or ids, cache, index, now, not direct)
        if result[0] == "missing" and direct and len(ids) > len(direct):
            resolved = choose_offer(target, ids[len(direct):], cache, index, now, discovered=True)
            if resolved[0] != "missing":
                result = resolved
        if result[0] == "missing" and max_searches:
            known_fallback[bid] = result
            discovery.append((bid, target))
        else:
            record(bid, target, result)
    # Retain known-store progress even if discovery cannot finish.
    checkpoint(state)

    if discovery and not any(k.startswith("known_products:") for k in errors):
        indexed = defaultdict(set)
        if index:
            lookup_offers(index, "indexed_products")
            for sid in index:
                item = cache.get(sid)
                if item:
                    for prop in item.get("LocalizedProperties") or ():
                        label = prop.get("ProductTitle") or ""
                        key = title_key(label)
                        indexed[key].add(sid)
                        for standard in (" standard edition", " édition standard", " edition standard"):
                            if key.endswith(standard):
                                indexed[key[:-len(standard)]].add(sid)
        # Prefer search coverage over index-only guesses, but do not redo
        # exact index observations for already verified offers.
        deferred, searchable = [], {}
        for bid, target in discovery:
            ids = sorted(indexed.get(target["title_key"], ()))
            result = choose_offer(target, ids, cache, index, now, discovered=True)
            if result[0] == "accepted" and not any(k.startswith("indexed_products:") for k in errors):
                record(bid, target, result)
            else:
                deferred.append((bid, target, ids))
                searchable.setdefault(target["title_key"], target["title"])
        checkpoint(state)

        search_keys = list(searchable)[:max_searches]
        can_search = not any(k.startswith("indexed_products:") for k in errors)
        hits, failed = bounded_requests(search_keys, lambda key: search(searchable[key]), workers) if can_search else ({}, {})
        for key, message in sorted(failed.items()):
            errors[f"search:{key}"] = message
        # Do not issue further Store requests after any search failure. A
        # successful search for an unhydrated ID remains unavailable, not a miss.
        if not failed:
            lookup_offers((sid for ids in hits.values() for sid in ids), "found_products")
        for bid, target, indexed_ids in deferred:
            key = target["title_key"]
            ids = sorted(set(indexed_ids) | set(hits.get(key, ())))
            waiting_for_products = any(sid not in cache for sid in hits.get(key, ()))
            incomplete = waiting_for_products or key not in hits and bool(not can_search or failed)
            if waiting_for_products:
                counts["unhydrated_candidates"] += 1
            if key not in hits and key not in search_keys and can_search:
                counts["search_deferred"] += 1
            result = choose_offer(target, ids, cache, index, now, discovered=True, incomplete=incomplete)
            if result[0] == "missing" and known_fallback.get(bid, (None, None))[1]:
                result = known_fallback[bid]
            record(bid, target, result)
        counts["title_searches"] = len(hits)
    else:
        for bid, target in discovery:
            record(bid, target, ("unavailable", None, None, None))

    for name in ("accepted", "ambiguous", "missing", "unavailable", "retained_on_error", "retained_last_price"):
        counts.setdefault(name, 0)
    checkpoint(state)
    return {
        "checked_at": now.isoformat(), "target_count": len(targets), "game_pass_index_complete": index is not None,
        "counts": dict(counts), "request_errors": errors, "rows": sorted(rows, key=lambda row: int(row["boosteroid_id"])),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-searches", type=int, default=190)
    args = parser.parse_args()
    if not 1 <= args.workers <= 8 or not 0 <= args.max_searches <= 250:
        parser.error("workers must be 1–8 and max-searches 0–250")
    try:
        if args.state.is_symlink() or args.output_dir.is_symlink():
            raise ValueError("Xbox price outputs must not be symlinks")
        report_path = args.output_dir / "summary.json"
        if args.state.resolve() in {args.input.resolve(), report_path.resolve()}:
            raise ValueError("Xbox price state, input and report paths must be different")
        if report_path.resolve() == args.input.resolve():
            raise ValueError("Xbox price report cannot overwrite the catalogue source")
        targets = load_targets(args.input)
        state = load_state(args.state) if args.state.exists() else empty_state()
        report = refresh(targets, state, datetime.now(UTC), args.workers, args.max_searches,
                         checkpoint=lambda latest: write_json(args.state, latest))
        write_json(report_path, report)
        print("Xbox PC FR refresh: " + ", ".join(f"{key}={value}" for key, value in report["counts"].items()))
        if report["request_errors"]:
            print("Xbox store request failures are in the private summary; previous verified prices are retained.",
                  file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f"Xbox price refresh failed: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
