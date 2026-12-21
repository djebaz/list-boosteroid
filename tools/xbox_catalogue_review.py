"""Review Microsoft Store PC matches for Boosteroid's Xbox entries; never publish."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import UTC, datetime, timedelta
import hashlib
import io
import json
from pathlib import Path
import re
import sys
import time
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

from xbox_price_poc import CSV_COLUMNS, LIMIT, OUTPUT, fetch, quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src-py"))
from game_identity import identity_decision, normalized

DEFAULT_INPUT = ROOT / "data/input/boosteroid-catalogue.csv"
PC_INDEX_URL = "https://catalog.gamepass.com/sigls/v2"
PC_INDEX_ID = "fdd9e2a7-0fee-49f6-ad69-4354098401ff"  # Microsoft PC collection, not a game mapping.
STORE_ID = re.compile(r"[A-Z0-9]{12}")
STORE_PATH = re.compile(r"/(?:games/)?store/(?:[^/]+/)?([A-Z0-9]{12})(?:/|$)", re.I)
CHECKPOINT = "review-checkpoint.json"
REVIEW_COLUMNS = ("boosteroid_id", "boosteroid_title", "match_status", "source", "title_check",
                  "notes", "boosteroid_store_url", "boosteroid_publisher", "boosteroid_developer",
                  "quote_status", "observed_at", *CSV_COLUMNS[0:2],
                  *CSV_COLUMNS[3:])


def direct_ids(value):
    found = set()
    for link in value.split("|"):
        try:
            parsed = urlsplit(link.strip())
            host = parsed.hostname or ""
        except ValueError:
            continue
        if parsed.scheme != "https":
            continue
        if host in {"xbox.com", "www.xbox.com"}:
            part = STORE_PATH.search(parsed.path)
            raw = part.group(1) if part else ""
        elif host == "apps.microsoft.com":
            raw = parsed.path.rstrip("/").split("/")[-1] if "/detail/" in parsed.path.lower() else ""
        elif host in {"microsoft.com", "www.microsoft.com"} and parsed.path.lower() == "/store/apps":
            raw = next(iter(parse_qs(parsed.query).get("productid", ())), "")
        else:
            continue
        if STORE_ID.fullmatch(raw.upper()) and any(c.isdigit() for c in raw):
            found.add(raw.upper())
    return sorted(found)


def load_targets(source):
    rows = csv.DictReader(io.StringIO(source.decode("utf-8-sig"), newline=""), delimiter=";")
    if not {"id", "title", "store_urls", "platforms", "launch_platforms"} <= set(rows.fieldnames or ()):
        raise ValueError("Not a Boosteroid source CSV: expected id, title and storefront fields")
    result = []
    for row in rows:
        if any(row[k] is None for k in ("id", "title", "store_urls", "platforms", "launch_platforms")):
            raise ValueError("Incomplete input CSV row")
        tokens = {x.strip().casefold() for k in ("platforms", "launch_platforms")
                  for x in re.split(r"[|;,]", row[k])}
        if tokens & {"xbox", "microsoft store", "windows store"} or re.search(r"\(xbox\)\s*$", row["title"], re.I):
            result.append({"boosteroid_id": row["id"], "boosteroid_title": row["title"],
                           "boosteroid_store_url": row["store_urls"], "boosteroid_publisher": row.get("publisher") or "",
                           "boosteroid_developer": row.get("developer") or "", "ids": direct_ids(row["store_urls"])})
    if not result:
        raise ValueError("No Xbox entries found in the Boosteroid CSV")
    return result


def pc_index():
    query = urlencode({"id": PC_INDEX_ID, "market": "FR", "language": "fr-FR"})
    with urlopen(f"{PC_INDEX_URL}?{query}", timeout=15) as response:
        body = response.read(256 * 1024 + 1)
    if len(body) > 256 * 1024:
        raise ValueError("Microsoft PC index response exceeded the probe limit")
    rows = json.loads(body)
    ids = sorted({r["id"].upper() for r in rows if isinstance(r, dict)
                  and isinstance(r.get("id"), str) and STORE_ID.fullmatch(r["id"].upper())})
    if not ids or len(ids) > 900:
        raise ValueError("Unexpected Microsoft PC index size")
    return ids


def summarize(store_id, product, now):
    result = quote(store_id, product, now)
    titles = sorted({p["ProductTitle"] for p in (product or {}).get("LocalizedProperties", ())
                     if isinstance(p.get("ProductTitle"), str) and p["ProductTitle"]})
    if result.get("title") is None and titles:
        result["title"] = titles[0]
    return {**result, "titles": titles, "observed_at": now.isoformat()}


def review_rows(targets, state):
    quotes = state["quotes"]
    index = defaultdict(set)
    for sid in state["index_ids"] or ():
        q = quotes.get(sid, {})
        if q.get("status") not in (None, "missing_product", "not_a_game"):
            for title in q.get("titles", ()):
                if normalized(title):
                    index[normalized(title)].add(sid)
    ready = set(state["index_ids"] or ()) <= quotes.keys() and state["index_ids"] is not None
    result = []
    for target in targets:
        source_title = target["boosteroid_title"]
        direct = target["ids"]
        source = "store_link" if direct else "pc_index"
        ids = direct or sorted(index.get(normalized(source_title), ()))
        base = {k: v for k, v in target.items() if k != "ids"}
        if not ids:
            status = "no_index_match" if ready else "index_incomplete" if state["discover"] else "missing_store_id"
            result.append(dict(base, match_status=status, source=source))
            continue
        for sid in ids:
            q = quotes.get(sid, {})
            checks = [identity_decision(source_title, title) for title in q.get("titles", ())]
            if any(kind == "same_game" for kind, _ in checks):
                identity, notes = "same_game", ""
            elif checks:
                kind, reasons = next((t for t in checks if t[0] == "manual_review"), checks[0])
                identity, notes = kind, "; ".join(reasons)
            else:
                identity, notes = "unknown", ""
            if not q:
                status = "not_queried"
            elif len(ids) > 1:
                status = "ambiguous_store_id" if direct else "ambiguous_title"
            elif not direct:
                status = "title_candidate"  # Never auto-accept a title-only match.
            elif identity != "same_game":
                status = "review_direct_identity"
            else:
                status = "direct_title_match"
            clean = {k: v for k, v in q.items() if k not in {"status", "titles", "store_id"}}
            result.append(dict(base, **clean, store_id=sid, match_status=status,
                               source=source, title_check=identity, notes=notes,
                               quote_status=q.get("status", "not_queried")))
    return result


def write_json(path, data):
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)


def write_review(rows):
    def cell(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    swap = OUTPUT / "review.csv.tmp"
    with swap.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, REVIEW_COLUMNS, delimiter=";", lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: cell(r.get(k)) for k in REVIEW_COLUMNS} for r in rows)
    swap.replace(OUTPUT / "review.csv")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--discover", action="store_true", help="Propose missing IDs from the PC Game Pass product index")
    parser.add_argument("--resume", action="store_true", help="Reuse a checkpoint for the same CSV and mode (up to 2 hours)")
    parser.add_argument("--max-batches", type=int, default=50, help="Maximum product requests this invocation (1–50)")
    args = parser.parse_args()
    if not 1 <= args.max_batches <= 50:
        parser.error("--max-batches must be between 1 and 50")

    try:
        source = args.catalogue.read_bytes()
        targets = load_targets(source)
        fingerprint = hashlib.sha256(source).hexdigest()
        key = {"version": 1, "input_sha256": fingerprint, "discover": args.discover}
        OUTPUT.mkdir(parents=True, exist_ok=True)
        path = OUTPUT / CHECKPOINT
        now = datetime.now(UTC)
        if args.resume:
            if not path.exists():
                raise ValueError("No checkpoint found; run without --resume first")
            state = json.loads(path.read_text(encoding="utf-8"))
            if any(state.get(k) != v for k, v in key.items()) or now - datetime.fromisoformat(
                    state["started_at"]) > timedelta(hours=2):
                raise ValueError("Checkpoint is stale or from another CSV/mode; rerun without --resume")
        else:
            state = dict(key, started_at=now.isoformat(), index_ids=None, quotes={})
            write_json(path, state)

        direct = list(dict.fromkeys(i for row in targets for i in row["ids"]))
        phases = ["direct", "discovery"] if args.discover and any(not r["ids"] for r in targets) else ["direct"]
        stopped, requests = None, 0
        try:
            for phase in phases:
                if phase == "discovery" and state["index_ids"] is None:
                    if requests >= args.max_batches:
                        stopped = "batch_budget"
                        break
                    print("Reading the Microsoft PC product index…", flush=True)
                    state["index_ids"] = pc_index()
                    write_json(path, state)
                ids = direct if phase == "direct" else state["index_ids"]
                pending = [i for i in ids if i not in state["quotes"]]
                for start in range(0, len(pending), LIMIT):
                    if requests >= args.max_batches:
                        stopped = "batch_budget"
                        break
                    batch = pending[start:start + LIMIT]
                    if requests:
                        time.sleep(1)
                    data = {p["ProductId"]: p for p in fetch(batch)["Products"]}
                    observed = datetime.now(UTC)
                    state["quotes"].update({i: summarize(i, data.get(i), observed) for i in batch})
                    requests += 1
                    write_json(path, state)
                    print(f"{phase}: {min(start + LIMIT, len(pending))}/{len(pending)} pending IDs", flush=True)
                if stopped:
                    break
        except (URLError, TimeoutError) as exc:
            stopped = f"{type(exc).__name__}: {exc}"
        out = review_rows(targets, state)
        write_json(OUTPUT / "review.json", {
            "catalogue_rows": len(targets), "output_rows": len(out), "stopped": stopped,
            "index_complete": state["index_ids"] is not None and set(state["index_ids"]) <= state["quotes"].keys(),
            "statuses_by_row": dict(Counter(r["match_status"] for r in out)), "rows": out,
        })
        write_review(out)
        print(f"{len(targets)} Xbox catalogue entries; review tmp/xbox-price-poc/review.csv")
        if stopped:
            print(f"Paused: {stopped}. Rerun with the same options and --resume.", file=sys.stderr)
            return 2
        return 0
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(1, f"Microsoft catalogue review failed: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
