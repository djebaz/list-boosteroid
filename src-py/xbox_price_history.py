"""Versioned private FR/EUR Xbox observations and their public projection."""
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from steam_price_history import append_quote, valid_time, validate_points
from xbox_store import NON_PURCHASE_GAME, STORE_ID, direct_ids, title_key


DATA_PATH = "data/xbox-price-watch/state.json"
ENTRY_ID = re.compile(r"[1-9][0-9]{0,15}")
STOREFRONT_NAMES = {"xbox", "microsoft store", "windows store", "xbox / microsoft store"}
NON_GAME_CONTENT = {"beta", "demo", "playtest", "dlc", "add-on", "addon", "trailer", "trial"}
PUBLIC_FIELDS = {"store_id", "game_pass", "verified_at", "history"}


def empty_state():
    return {"version": 1, "country": "FR", "currency": "EUR", "entries": {}}


def is_xbox_entry(row):
    title = row.get("title") or ""
    if str(row.get("content_type") or "").casefold() in NON_GAME_CONTENT:
        return False
    if NON_PURCHASE_GAME.search(title_key(title)):
        return False
    explicit = (row.get("launch_platforms") or "").strip()
    platform = explicit or row.get("platforms") or ""
    tokens = {val.strip().casefold() for val in re.split(r"[|;,]", platform) if val.strip()}
    if explicit and tokens:
        return bool(tokens & STOREFRONT_NAMES)
    if row.get("steam_member") is True:
        return False
    urls = row.get("store_url") or row.get("store_urls") or ""
    return bool(tokens & STOREFRONT_NAMES or direct_ids(urls)
                or re.search(r"\((?:xbox|microsoft store|windows store)\)\s*$", title, re.I))


def validate_offer(entry, private=False):
    keys = PUBLIC_FIELDS | {"title_key"} if private else PUBLIC_FIELDS
    if not isinstance(entry, dict) or not keys <= entry.keys() <= keys | {"source_store_id"}:
        raise ValueError("Invalid Xbox price entry shape")
    if not isinstance(entry["store_id"], str) or not STORE_ID.fullmatch(entry["store_id"]):
        raise ValueError("Invalid Xbox store product ID")
    anchor = entry.get("source_store_id")
    if "source_store_id" in entry and (not isinstance(anchor, str) or not STORE_ID.fullmatch(anchor)
                                      or anchor == entry["store_id"]):
        raise ValueError("Invalid linked Xbox source product ID")
    if entry["game_pass"] is not None and type(entry["game_pass"]) is not bool:
        raise ValueError("Invalid Xbox PC Game Pass status")
    verified = entry["verified_at"]
    history = entry["history"]
    if not isinstance(history, list):
        raise ValueError("Invalid Xbox price history")
    if history:
        validate_points(history)
        if not valid_time(verified) or verified < history[-1][0] or any(
                p[2] <= 0 or p[4] is not False for p in history):
            raise ValueError("Xbox history must contain verified paid PC purchase prices")
    elif verified is not None:
        raise ValueError("Xbox price verification date without a price")
    if private and (not isinstance(entry["title_key"], str) or not entry["title_key"]
                    or len(entry["title_key"]) > 250):
        raise ValueError("Invalid private Xbox price identity")


def load_state(path):
    if path is None:
        return empty_state()
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular Xbox price state file")
    state = json.loads(path.read_text(encoding="utf-8"))
    defaults = empty_state()
    if (not isinstance(state, dict) or set(state) != set(defaults)
            or type(state["version"]) is not int or state["version"] != defaults["version"]
            or state["country"] != defaults["country"] or state["currency"] != defaults["currency"]
            or not isinstance(state["entries"], dict)):
        raise ValueError("Expected version 1 French EUR Xbox price state")
    for bid, entry in state["entries"].items():
        if not ENTRY_ID.fullmatch(bid):
            raise ValueError("Invalid Boosteroid ID in Xbox price state")
        validate_offer(entry, private=True)
    return state


def write_json(path, payload):
    """Replace a complete UTF-8 document on the destination filesystem."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError("Xbox report output must not be a symlink")
    temp = None
    try:
        with NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as handle:
            temp = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def belongs(entry, row):
    explicit = direct_ids(row.get("store_url") or row.get("store_urls") or "")
    anchor = entry.get("source_store_id")
    return (anchor in explicit) if anchor else not explicit or entry["store_id"] in explicit


def record_observation(previous, identity, store_id, game_pass, now, amounts, *, source_store_id=None):
    if previous and previous["store_id"] == store_id and previous["title_key"] == identity:
        entry = dict(previous, history=[list(point) for point in previous["history"]])
    else:
        entry = {"store_id": store_id, "title_key": identity, "history": [],
                 "game_pass": None, "verified_at": None}
    if source_store_id and source_store_id != store_id:
        entry["source_store_id"] = source_store_id
    else:
        entry.pop("source_store_id", None)
    # A missing/failed index is not evidence that the game left Game Pass.
    # Publish unknown for this run instead of claiming stale availability.
    entry["game_pass"] = game_pass
    if amounts is not None:
        if entry["verified_at"] is not None and now < entry["verified_at"]:
            raise ValueError("Cannot write an out-of-order Xbox price observation")
        append_quote({"xbox": entry["history"]}, "xbox", now, amounts)
        entry["verified_at"] = now
    validate_offer(entry, private=True)
    return entry


def validate_public_history(history, records):
    if not isinstance(history, dict):
        raise ValueError("Invalid public Xbox price history")
    eligible = {str(row["boosteroid_id"]): row for row in records if is_xbox_entry(row)}
    for bid, entry in history.items():
        if not isinstance(bid, str) or not ENTRY_ID.fullmatch(bid) or bid not in eligible:
            raise ValueError("Xbox history does not belong to an eligible catalogue offer")
        validate_offer(entry)
        if not belongs(entry, eligible[bid]):
            raise ValueError("Xbox history does not belong to the catalogue offer's storefront ID")


def public_history(records, state):
    records = list(records)
    entries = state["entries"]
    output = {}
    for row in records:
        if not is_xbox_entry(row):
            continue
        bid = str(row["boosteroid_id"])
        entry = entries.get(bid)
        if (entry and entry["title_key"] == title_key(row["title"]) and belongs(entry, row)
                and (entry["history"] or entry["game_pass"] is True)):
            output[bid] = {key: entry[key] for key in sorted(PUBLIC_FIELDS | ({"source_store_id"} & entry.keys()))}
    validate_public_history(output, records)
    return output
