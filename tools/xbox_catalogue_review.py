"""Review Microsoft Store PC matches for Boosteroid's Xbox entries; never publish."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import csv
from datetime import UTC, datetime, timedelta
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen

from xbox_price_poc import CSV_COLUMNS, LIMIT, OUTPUT, fetch, quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src-py"))
from game_identity import identity_decision, normalized

DEFAULT_INPUT = ROOT / "data/input/boosteroid-catalogue.csv"
PC_INDEX_URL = "https://catalog.gamepass.com/sigls/v2"
STORE_SEARCH_URL = "https://displaycatalog.mp.microsoft.com/v7.0/productFamilies/autosuggest"
PC_INDEX_ID = "fdd9e2a7-0fee-49f6-ad69-4354098401ff"  # Microsoft PC collection, not a game mapping.
STORE_ID = re.compile(r"[A-Z0-9]{12}")
STORE_PATH = re.compile(r"/(?:games/)?store/(?:[^/]+/)?([A-Z0-9]{12})(?:/|$)", re.I)
CHECKPOINT = "review-checkpoint.json"
REVIEW_COLUMNS = ("boosteroid_id", "boosteroid_title", "store_search_raw_titles", "match_status", "source", "title_check",
                  "notes", "boosteroid_store_url", "boosteroid_publisher", "boosteroid_developer",
                  "quote_status", "observed_at", "pc_game_pass", *CSV_COLUMNS[0:2],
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


def search_title(title):
    return re.sub(r"\s*[([](?:xbox|microsoft store|windows store)[)\]]\s*$", "", title, flags=re.I).strip()


PLATFORM_LABELS = frozenset({
    "pc", "pc edition", "win", "windows", "windows version", "windows edition",
    "windows 10", "for windows", "for windows 10", "pour windows", "pour windows 10",
})
STANDALONE_PLATFORM = re.compile(
    r"(?:(?:\s*[-–—:]\s*|\s+)(?:for windows(?: 10)?|pour windows(?: 10)?|"
    r"windows edition|windows version|pc edition)|\s+[-–—]\s+pc)\s*$",
    re.I,
)


def store_title_key(title):
    """Strip known platform labels without losing edition or status text."""
    stem, *rest = re.split(r"[(|]", title, maxsplit=1)
    if rest:
        labels = [normalized(part) for part in re.split(r"[()|]", rest[0])]
        labels = [label for label in labels if label]
        if not labels or not all(label in PLATFORM_LABELS for label in labels):
            return normalized(title)
    return normalized(STANDALONE_PLATFORM.sub("", stem.rstrip(" -–—:")))


def store_candidate_key(base, key):
    labels = ("standard edition", "édition standard", "edition standard")
    return bool(key) and (key == base or any(
        key in {f"{base} {label}", f"{label} {base}"} for label in labels
    ))


def store_candidates(title, raw_titles=None):
    """Return possible PC catalogue IDs, never a verified mapping."""
    base = normalized(title)
    if not base:
        return []
    query = urlencode({"query": search_title(title), "market": "FR", "languages": "fr-FR",
                       "platformdependencyname": "windows.desktop", "productFamilyNames": "Games",
                       "topProducts": 10})
    with urlopen(f"{STORE_SEARCH_URL}?{query}", timeout=15) as response:
        payload = response.read(256 * 1024 + 1)
    if len(payload) > 256 * 1024:
        raise ValueError("Microsoft Store search response exceeded the probe limit")
    data = json.loads(payload)
    hits = {}
    for family in data["Results"]:
        for item in family["Products"]:
            title_found = item.get("Title", "")
            if raw_titles is not None and isinstance(title_found, str) and title_found:
                if title_found not in raw_titles:
                    raw_titles.append(title_found)
            sid = item.get("ProductId", "").upper()
            if item.get("Type") != "Game" or not STORE_ID.fullmatch(sid):
                continue
            if store_candidate_key(base, store_title_key(title_found)):
                hits[sid] = {"store_id": sid, "search_title": title_found}
    return sorted(hits.values(), key=lambda h: h["store_id"])


def pc_match_index(state):
    index = defaultdict(set)
    quotes = state["quotes"]
    for sid in state["index_ids"] or ():
        q = quotes.get(sid, {})
        if q.get("status") not in (None, "missing_product", "not_a_game"):
            for title in q.get("titles", ()):
                if normalized(title):
                    index[normalized(title)].add(sid)
    return index


def summarize(store_id, product, now):
    result = quote(store_id, product, now)
    titles = sorted({p["ProductTitle"] for p in (product or {}).get("LocalizedProperties", ())
                     if isinstance(p.get("ProductTitle"), str) and p["ProductTitle"]})
    if result.get("title") is None and titles:
        result["title"] = titles[0]
    return {**result, "titles": titles, "observed_at": now.isoformat()}


def review_rows(targets, state):
    quotes = state["quotes"]
    index = pc_match_index(state)
    pc_ids = set(state["index_ids"] or ())
    ready = set(state["index_ids"] or ()) <= quotes.keys() and state["index_ids"] is not None
    result = []
    for target in targets:
        source_title = target["boosteroid_title"]
        direct = target["ids"]
        source = "store_link" if direct else "pc_index"
        ids = direct or sorted(index.get(normalized(source_title), ()))
        base = {k: v for k, v in target.items() if k != "ids"}
        title_key = normalized(source_title)
        raw_titles = state.get("store_raw_titles", {}).get(title_key)
        if raw_titles is not None:
            base["store_search_raw_titles"] = raw_titles
        search_hits = state["searches"].get(title_key)
        discovered = {hit["store_id"]: hit["search_title"] for hit in search_hits or ()}
        ids = list(dict.fromkeys([*ids, *discovered]))
        if not ids:
            if search_hits is not None:
                status, source = "no_store_candidate", "store_search"
            elif state["store_search"]:
                status, source = "store_search_pending", "store_search"
            else:
                status = "no_index_match" if ready else "index_incomplete" if state["discover"] else "missing_store_id"
            result.append(dict(base, match_status=status, source=source, pc_game_pass="unknown"))
            continue
        for sid in ids:
            q = quotes.get(sid, {})
            from_search = sid in discovered and sid not in direct
            origin = "store_search" if from_search else source
            names = list(q.get("titles", ()))
            if from_search:
                names.append(discovered[sid])
            checks = [identity_decision(source_title, title) for title in names]
            if any(kind == "same_game" for kind, _ in checks):
                identity, notes = "same_game", ""
            elif from_search and any(store_title_key(title) == normalized(source_title) for title in names):
                identity, notes = "same_game", "windows_platform_suffix"
            elif checks:
                identity, reasons = next((t for t in checks if t[0] == "manual_review"), checks[0])
                notes = "; ".join(reasons)
            else:
                identity, notes = "unknown", ""
            if not q:
                status = "not_queried"
            elif from_search:
                status = "store_candidate" if identity == "same_game" else "store_edition_candidate"
            elif direct and len(direct) > 1:
                status = "ambiguous_store_id"
            elif not direct:
                status = "title_candidate" if len(ids) == 1 else "ambiguous_title"
            elif identity != "same_game":
                status = "review_direct_identity"
            else:
                status = "direct_title_match"
            clean = {k: v for k, v in q.items() if k not in {"status", "titles", "store_id"}}
            if from_search and not clean.get("title"):
                clean["title"] = discovered[sid]
            pass_status = "listed" if sid in pc_ids else "not_listed" if state["index_ids"] is not None else "unknown"
            result.append(dict(base, **clean, store_id=sid, match_status=status,
                               source=origin, title_check=identity, notes=notes, pc_game_pass=pass_status,
                               quote_status=q.get("status", "not_queried")))
    return result


def write_json(path, data):
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)


def write_review(rows):
    def cell(value):
        if isinstance(value, list):
            value = " | ".join(value) if value else "(no results)"
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    swap = OUTPUT / "review.csv.tmp"
    with swap.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, REVIEW_COLUMNS, delimiter=";", lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: cell(r.get(k)) for k in REVIEW_COLUMNS} for r in rows)
    swap.replace(OUTPUT / "review.csv")


def parallel_requests(items, request, save, workers):
    """Stop adding work on a network failure; checkpoint completed in-flight work."""
    items = iter(items)
    failure = None
    pending = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            while failure is None and len(pending) < workers:
                try:
                    item = next(items)
                except StopIteration:
                    break
                pending[pool.submit(request, item)] = item
            if not pending:
                return failure
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            successes = []
            for future in done:
                item = pending.pop(future)
                try:
                    result = future.result()
                except (URLError, TimeoutError, ConnectionError) as exc:
                    if failure is None:
                        failure = exc
                else:
                    successes.append((item, result))
            for item, result in successes:
                save(item, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--discover", action="store_true", help="Propose missing IDs from the PC Game Pass product index")
    parser.add_argument("--store-search", action="store_true", help="Search all Microsoft Store PC offers for unresolved entries")
    parser.add_argument("--max-searches", type=int, default=25, help="Max new Store title searches in this run (1–200)")
    parser.add_argument("--resume", action="store_true", help="Reuse a checkpoint for the same CSV and mode (up to 2 hours)")
    parser.add_argument("--max-batches", type=int, default=50, help="Maximum product requests this invocation (1–50)")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent Microsoft requests (1–8)")
    args = parser.parse_args()
    if not 1 <= args.workers <= 8:
        parser.error("--workers must be between 1 and 8")
    if not 1 <= args.max_batches <= 50:
        parser.error("--max-batches must be between 1 and 50")

    if not 1 <= args.max_searches <= 200:
        parser.error("--max-searches must be between 1 and 200")

    try:
        source = args.catalogue.read_bytes()
        targets = load_targets(source)
        fingerprint = hashlib.sha256(source).hexdigest()
        key = {"version": 6, "input_sha256": fingerprint, "discover": args.discover,
               "store_search": args.store_search}
        OUTPUT.mkdir(parents=True, exist_ok=True)
        path = OUTPUT / CHECKPOINT
        now = datetime.now(UTC)
        if args.resume:
            if not path.exists():
                raise ValueError("No checkpoint found; run without --resume first")
            state = json.loads(path.read_text(encoding="utf-8"))
            if state.get("version") == 1:
                state = dict(state, version=6, store_search=args.store_search, searches={},
                             store_raw_titles={}, quotes={})
            elif state.get("version") in (2, 3, 4):
                # Earlier empty results may have rejected a platform label.
                state = dict(state, version=6, quotes={}, store_raw_titles=state.get("store_raw_titles", {}), searches={
                    title: hits for title, hits in state["searches"].items() if hits
                })
            elif state.get("version") == 5:
                # Kept searches are still useful, but old quotes lack the stricter product validation.
                state = dict(state, version=6, quotes={})
            if any(state.get(k) != v for k, v in key.items()) or now - datetime.fromisoformat(
                    state["started_at"]) > timedelta(hours=2):
                raise ValueError("Checkpoint is stale or from another CSV/mode; rerun without --resume")
            write_json(path, state)
        else:
            state = dict(key, started_at=now.isoformat(), index_ids=None, quotes={}, searches={}, store_raw_titles={})
            write_json(path, state)

        direct = list(dict.fromkeys(i for row in targets for i in row["ids"]))
        phases = ["direct", "discovery"] if args.discover and any(not r["ids"] for r in targets) else ["direct"]
        stopped, requests, searches = None, 0, 0

        def load_prices(ids, label):
            nonlocal stopped, requests
            pending = [i for i in dict.fromkeys(ids) if i not in state["quotes"]]
            all_batches = [pending[start:start + LIMIT] for start in range(0, len(pending), LIMIT)]
            batches = all_batches[:args.max_batches - requests]
            completed = 0

            def save_batch(batch, response):
                nonlocal completed, requests
                data = {p["ProductId"]: p for p in response["Products"]}
                observed = datetime.now(UTC)
                state["quotes"].update({i: summarize(i, data.get(i), observed) for i in batch})
                requests += 1
                completed += len(batch)
                write_json(path, state)
                print(f"{label}: {completed}/{len(pending)} pending IDs", flush=True)

            failure = parallel_requests(batches, fetch, save_batch, args.workers)
            if failure is not None:
                stopped = f"{type(failure).__name__}: {failure}"
            elif len(batches) < len(all_batches):
                stopped = "batch_budget"

        try:
            for phase in phases:
                if phase == "discovery" and state["index_ids"] is None:
                    if requests >= args.max_batches:
                        stopped = "batch_budget"
                        break
                    print("Reading the Microsoft PC product index…", flush=True)
                    state["index_ids"] = pc_index()
                    write_json(path, state)
                load_prices(direct if phase == "direct" else state["index_ids"], phase)
                if stopped:
                    break
            if args.store_search and not stopped:
                indexed = pc_match_index(state)
                priced = {i for i, q in state["quotes"].items() if q["status"] == "quoted"}
                pending_titles = {}
                for row in targets:
                    title = row["boosteroid_title"]
                    title_key = normalized(title)
                    if not title_key or title_key in state["searches"]:
                        continue
                    if priced.intersection(row["ids"] or indexed.get(title_key, ())):
                        continue
                    pending_titles.setdefault(title_key, title)

                def search_store(item):
                    raw_titles = []
                    return store_candidates(item[1], raw_titles), raw_titles

                def save_search(item, result):
                    nonlocal searches
                    title_key, title = item
                    state["searches"][title_key], state["store_raw_titles"][title_key] = result
                    searches += 1
                    write_json(path, state)
                    print(f"store search {searches}: {title}", flush=True)

                failure = parallel_requests(list(pending_titles.items())[:args.max_searches],
                                            search_store, save_search, args.workers)
                if failure is not None:
                    stopped = f"{type(failure).__name__}: {failure}"
                else:
                    load_prices((hit["store_id"] for hits in state["searches"].values() for hit in hits),
                                "Store candidates")
                    if not stopped and len(pending_titles) > args.max_searches:
                        stopped = "search_budget"
        except (URLError, TimeoutError, ConnectionError) as exc:
            stopped = f"{type(exc).__name__}: {exc}"
        out = review_rows(targets, state)
        write_json(OUTPUT / "review.json", {
            "catalogue_rows": len(targets), "output_rows": len(out), "stopped": stopped,
            "index_complete": state["index_ids"] is not None and set(state["index_ids"]) <= state["quotes"].keys(),
            "store_titles_searched": len(state["searches"]),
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
