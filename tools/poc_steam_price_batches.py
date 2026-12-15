r"""Probe Steam's undocumented price-only batching without changing catalogue data.

Example (PowerShell, from the repository root):
    git show origin/catalogue-data:data/output/boosteroid-only_steam_curated.csv |
        python .\tools\poc_steam_price_batches.py - --spot-check 3
"""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


STORE = "https://store.steampowered.com/api/appdetails"
FIELDS = ("steam_appid", "title", "status", "currency", "initial_minor", "final_minor", "discount_percent")


def sample(stream, limit):
    """None selects the whole verified-ID inventory, even without cached prices."""
    reader = csv.DictReader(stream, delimiter=";", strict=True)
    if not {"steam_appid", "title", "price_current", "currency"} <= set(reader.fieldnames or ()):
        raise ValueError("Expected a curated Steam CSV with App IDs, titles and prices.")
    items = {}
    for row in reader:
        # Drain stdin so a piped git show can finish after the sample fills.
        if limit is not None and len(items) == limit:
            continue
        key = (row["steam_appid"] or "").strip()
        if not key.isascii() or not key.isdecimal() or not int(key):
            continue
        if limit is None:
            items.setdefault(key, row["title"] or "")
            continue
        if row["currency"] != "EUR":
            continue
        try:
            paid = float(row["price_current"] or "") > 0
        except ValueError:
            continue
        if paid:
            items.setdefault(key, row["title"] or "")
    if not items:
        raise ValueError("No Steam entries matched the requested selection.")
    return items


def request_prices(ids):
    params = urlencode({"appids": ",".join(ids), "cc": "fr", "l": "english", "filters": "price_overview"})
    request = Request(f"{STORE}?{params}", headers={
        "User-Agent": "BoosteroidSteamPriceBatchPOC/0.1 (local personal data export)",
        "Accept": "application/json",
    })
    with urlopen(request, timeout=20) as response:
        payload = json.load(response)
    if not isinstance(payload, dict):
        raise ValueError("Steam returned an unexpected response shape.")
    return payload


def quote(payload, appid):
    item = payload.get(appid)
    if not isinstance(item, dict):
        return "missing_response", ()
    if item.get("success") is not True:
        return "unsuccessful", ()
    data = item.get("data")
    overview = data.get("price_overview") if isinstance(data, dict) else None
    if not isinstance(overview, dict):
        return "no_price", ()
    if overview.get("currency") != "EUR":
        return "unexpected_currency", ()
    initial, final, discount = (overview.get(key) for key in ("initial", "final", "discount_percent"))
    if any(type(value) is not int for value in (initial, final, discount)) or not (0 <= final <= initial and 0 <= discount <= 100):
        return "invalid_price", ()
    return "priced", ("EUR", initial, final, discount)


def run(args, items):
    ids = list(items)
    quotes = {}
    started = time.monotonic()
    request_start = None

    def fetch(chunk):
        nonlocal request_start
        if request_start is not None:
            time.sleep(max(0, 2 - (time.monotonic() - request_start)))
        request_start = time.monotonic()
        return request_prices(chunk)

    batches = 0
    error = None
    attempted = 0
    for first in range(0, len(ids), args.batch_size):
        chunk = ids[first:first + args.batch_size]
        attempted += 1
        try:
            payload = fetch(chunk)
        except HTTPError as exc:
            reason = " (rate limited)" if exc.code == 429 else ""
            retry_after = exc.headers.get("Retry-After")
            error = f"HTTP {exc.code}{reason}" + (f"; Retry-After: {retry_after}" if retry_after else "")
        except (URLError, TimeoutError, ValueError) as exc:
            error = str(exc)
        if error is not None:
            quotes.update((appid, ("request_failed", ())) for appid in chunk)
            break
        quotes.update((appid, quote(payload, appid)) for appid in chunk)
        batches += 1
    batch_seconds = time.monotonic() - started

    for appid in ids[len(quotes):]:
        quotes[appid] = "not_checked", ()
    counts = Counter(status for status, _ in quotes.values())
    print(f"FR/EUR: {len(ids)} unique App IDs; {batches}/{attempted} batch requests completed in {batch_seconds:.2f} s.")
    print(", ".join(f"{key}={value}" for key, value in sorted(counts.items())))
    if error is not None:
        print(f"Stopped after batch {attempted}: {error}. No retry.", file=sys.stderr)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter=";", lineterminator="\n")
            writer.writerow(FIELDS)
            for appid, title in items.items():
                status, price = quotes[appid]
                writer.writerow((appid, title, status, *(price or ("",) * 4)))
        print(f"Report: {args.output}")

    if error is not None:
        return 2
    checks = Counter()
    n = min(args.spot_check, len(ids))
    for i in range(n):
        appid = ids[i * (len(ids) - 1) // max(1, n - 1)]
        try:
            single = quote(fetch([appid]), appid)
        except (URLError, TimeoutError, ValueError):
            checks["inconclusive"] += 1
            continue
        if single[0] != "priced" or quotes[appid][0] != "priced":
            checks["inconclusive"] += 1
        else:
            checks["match" if single == quotes[appid] else "mismatch"] += 1
    if n:
        print(f"Individual spot checks: {checks['match']} matched, {checks['mismatch']} mismatched, "
              f"{checks['inconclusive']} inconclusive.")
    return int(not counts["priced"] or checks["mismatch"] > 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("input", help="Curated Steam CSV path, or - for stdin.")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--limit", type=int, default=100, help="Maximum unique previously paid EUR IDs (default: 100).")
    selection.add_argument("--all", action="store_true", help="Probe every unique verified App ID, even without a cached price.")
    parser.add_argument("--batch-size", type=int, default=100, help="IDs per batch (default: 100).")
    parser.add_argument("--spot-check", type=int, default=0, help="Optional individual comparisons, 0 to 5.")
    parser.add_argument("--output", type=Path, help="Optional new report file; refuses to overwrite an existing file.")
    args = parser.parse_args()
    if not 1 <= args.limit <= 100 or not 1 <= args.batch_size <= 100 or not 0 <= args.spot_check <= 5:
        parser.error("--limit and --batch-size must be 1..100; --spot-check must be 0..5")
    if args.output and args.output.exists():
        parser.error("--output already exists")
    try:
        limit = None if args.all else args.limit
        if args.input == "-":
            sys.stdin.reconfigure(encoding="utf-8-sig", newline="")
            items = sample(sys.stdin, limit)
        else:
            with Path(args.input).open(encoding="utf-8-sig", newline="") as stream:
                items = sample(stream, limit)
        return run(args, items)
    except (OSError, ValueError, csv.Error) as exc:
        print(f"Price probe failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
