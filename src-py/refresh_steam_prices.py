"""Refresh French Steam prices, retain timelines, and report private changes."""

import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from steam_price_history import APP_ID, STATE_FILE, append_quote, load_state, valid_amounts
from steam_identity import load_registry, resolve_source


STORE = "https://store.steampowered.com/api/appdetails"
PRICE_FIELDS = ("initial", "final", "discount_percent")
REPORT_FIELDS = (
    "steam_appid", "title", "observed_utc_epoch", "baseline", "change",
    "old_initial_minor", "old_final_minor", "old_discount_percent", "old_permanently_free",
    "new_initial_minor", "new_final_minor", "new_discount_percent", "new_permanently_free",
    "base_price_changed",
)


def source_apps(path):
    registry = load_registry()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";", strict=True)
        if not {"platforms", "store_urls", "title", "is_free"} <= set(reader.fieldnames or ()):
            raise ValueError("Expected the raw Boosteroid CSV fields for Steam price refresh.")
        apps, free, unlinked = {}, set(), 0
        for row in reader:
            steam, appid, _ = resolve_source(row, registry)
            if not steam:
                continue
            if not appid:
                unlinked += 1
                continue
            apps.setdefault(appid, row["title"])
            if row["is_free"].strip().lower() == "true":
                free.add(appid)
    if not apps:
        raise ValueError("No linked Steam App IDs in the selected snapshot.")
    return apps, free, unlinked


def minor(text):
    try:
        value = Decimal(text) * 100
        if value.is_finite() and value == value.to_integral_value() and 0 <= value <= 100_000_000:
            return int(value)
    except InvalidOperation:
        pass
    return None


def curated_baseline(path):
    if path is None or not path.exists():
        return {}, set()
    values, free = defaultdict(set), set()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter=";", strict=True):
            appid = row["steam_appid"]
            if not APP_ID.fullmatch(appid) or row["api_status"] != "ok":
                continue
            if row["is_free"] == "true":
                free.add(appid)
                values[appid].add((0, 0, 0, True))
            elif row["currency"] == "EUR":
                initial, final = minor(row["price_original"]), minor(row["price_current"])
                discount = row["discount_percent"]
                if discount.isdecimal() and len(discount) <= 3 and valid_amounts(initial, final, int(discount)):
                    values[appid].add((initial, final, int(discount), False))
    # Conflicting cached rows are not a usable comparison baseline.
    return {key: next(iter(quotes)) for key, quotes in values.items() if len(quotes) == 1}, free


def request(ids, *, detail=False):
    query = {"appids": ",".join(ids), "cc": "fr", "l": "english"}
    if not detail:
        query["filters"] = "price_overview"
    req = Request(f"{STORE}?{urlencode(query)}", headers={
        "User-Agent": "BoosteroidSteamPriceRefresh/1.0 (catalogue price tracking)", "Accept": "application/json",
    })
    with urlopen(req, timeout=20) as response:
        if response.headers.get("Retry-After"):
            raise ValueError("Steam requested a cooldown; no retry attempted.")
        data = json.load(response)
    if not isinstance(data, dict) or set(data) != set(ids):
        raise ValueError("Steam did not return exactly the requested App IDs; no prices were applied.")
    return data


def quote(entry):
    if not isinstance(entry, dict) or type(entry.get("success")) is not bool:
        raise ValueError("Malformed Steam price result.")
    if not entry["success"]:
        return "unsuccessful", None
    data = entry.get("data")
    if data == []:
        return "no_price", None
    if not isinstance(data, dict):
        raise ValueError("Malformed Steam price data.")
    info = data.get("price_overview")
    if info is None:
        return "no_price", None
    if not isinstance(info, dict):
        raise ValueError("Malformed Steam price overview.")
    values = tuple(info.get(key) for key in PRICE_FIELDS)
    if info.get("currency") != "EUR" or not valid_amounts(*values):
        raise ValueError("Invalid French EUR quote from Steam.")
    return "priced", (*values, False)


def detail_quote(appid, entry):
    status, values = quote(entry)
    if status == "unsuccessful":
        return status, None
    data = entry.get("data")
    if not isinstance(data, dict) or str(data.get("steam_appid")) != appid or type(data.get("is_free")) is not bool:
        return "unverified_free_status", None
    if data["is_free"]:
        return "permanently_free", (0, 0, 0, True)
    return status, values


def describe_change(old, new):
    if old is None:
        return "first_observation"
    if tuple(old) == tuple(new):
        return "unchanged"
    if new[3] != old[3]:
        return "became_permanently_free" if new[3] else "no_longer_permanently_free"
    if old[2] == 0 < new[2]:
        return "sale_started"
    if new[2] == 0 < old[2]:
        return "sale_ended"
    if new[1] != old[1]:
        return "price_decreased" if new[1] < old[1] else "price_increased"
    return "base_or_discount_changed"


def refresh(apps, free, baseline, state, *, batch_size, free_checks, summary):
    ids = list(apps)
    results = {}
    checked = state["free_checked"]
    prior = state["apps"]
    known_free = free | {key for key, points in prior.items() if points[-1][4]}
    counts = summary["counts"]
    counts["promotions_started"] = counts["promotions_ended"] = 0
    def fetch(chunk, detail=False):
        summary["requests"] += 1
        return request(chunk, detail=detail), int(time.time())

    for start in range(0, len(ids), batch_size):
        chunk = ids[start:start + batch_size]
        payload, observed = fetch(chunk)
        for appid in chunk:
            status, values = quote(payload[appid])
            if values is not None and (appid in known_free or values[:2] == (0, 0)):
                # Optional purchases can have a price even when the game is free.
                status, values = "needs_free_verification", None
            results[appid] = (status, values, observed)

    candidates = sorted(
        (appid for appid, (status, _, _) in results.items() if status != "priced"),
        key=lambda appid: (results[appid][0] != "needs_free_verification",
                           checked.get(appid, 0), appid not in known_free, int(appid)),
    )
    for appid in candidates[:free_checks]:
        payload, observed = fetch([appid], detail=True)
        status, values = detail_quote(appid, payload[appid])
        checked[appid] = observed
        results[appid] = (status, values, observed)
        counts["free_checks"] += 1

    if not any(values is not None for _, values, _ in results.values()):
        raise ValueError("No verified Steam quote or permanent-free status returned.")
    changes = []
    for appid, (status, values, observed) in results.items():
        counts[status] += 1
        points = prior.get(appid, [])
        if values is None:
            if points:
                counts["retained_last_observation"] += 1
            continue
        if not values[3] and values[0] > 0 and values[1] == 0:
            counts["zero_price_promotions"] += 1
        old = points[-1][1:] if points else baseline.get(appid)
        if old is not None and old[1] != values[1]:
            counts["final_price_decreased" if values[1] < old[1] else "final_price_increased"] += 1
        if old is not None and old[0] != values[0]:
            counts["base_price_changed"] += 1
        if old is not None and not old[3] and not values[3]:
            if old[2] == 0 and values[2] > 0:
                counts["promotions_started"] += 1
            if old[2] > 0 and values[2] == 0:
                counts["promotions_ended"] += 1
        source = "price_history" if points else "previous_curated_csv" if old else "none"
        change = describe_change(old, values)
        append_quote(prior, appid, observed, values)
        counts[change] += 1
        if change != "unchanged":
            # Keep titles as text when the private CSV is opened in a spreadsheet.
            title = apps[appid]
            if title.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
                title = "'" + title
            changes.append((appid, title, observed, source, change,
                            *(old or ("",) * 4), *values, old is not None and old[0] != values[0]))
    return changes


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    temporary.replace(path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Selected raw Boosteroid CSV.")
    parser.add_argument("--state", type=Path, help="Previous state JSON; may be absent on the first run.")
    parser.add_argument("--baseline", type=Path, help="Previous curated Steam CSV for first observations only.")
    parser.add_argument("--output-dir", type=Path, required=True, help="Private output directory.")
    parser.add_argument("--batch-size", type=int, choices=(100, 200), default=200)
    parser.add_argument("--free-checks", type=int, choices=range(31), default=20, metavar="0..30")
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary = {"status": "failed", "country": "FR", "currency": "EUR", "batch_size": args.batch_size,
               "requests": 0, "counts": Counter()}
    started = time.monotonic()
    try:
        apps, free, unlinked = source_apps(args.input)
        summary.update(appids=len(apps), unlinked_steam_rows=unlinked)
        if args.state is not None and args.state.is_symlink():
            raise ValueError("Steam price state must not be a symlink.")
        state = load_state(args.state if args.state and args.state.exists() else None)
        baseline, cached_free = curated_baseline(args.baseline)
        changes = refresh(apps, free | cached_free, baseline, state, batch_size=args.batch_size,
                          free_checks=args.free_checks, summary=summary)
        with (args.output_dir / "changes.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter=";", lineterminator="\n")
            writer.writerow(REPORT_FIELDS)
            writer.writerows(changes)
        write_json(args.output_dir / STATE_FILE, state)
        summary.update(status="complete", change_rows=len(changes))
    except HTTPError as exc:
        summary["error"] = f"Steam HTTP {exc.code}; stopped without retry"
        summary["http_status"] = exc.code
        retry = exc.headers.get("Retry-After", "") if exc.headers else ""
        if re.fullmatch(r"[0-9]{1,8}", retry):
            summary["retry_after_seconds"] = int(retry)
    except (OSError, ValueError, csv.Error, KeyError) as exc:
        summary["error"] = str(exc)
    summary["elapsed_seconds"] = round(time.monotonic() - started, 2)
    write_json(args.output_dir / "summary.json", summary)
    print(json.dumps(summary), file=sys.stdout if summary["status"] == "complete" else sys.stderr)
    return int(summary["status"] != "complete")


if __name__ == "__main__":
    raise SystemExit(main())
