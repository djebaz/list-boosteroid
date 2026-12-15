"""Resolve the Steam storefront reference without changing the source record."""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from game_identity import identity_decision

APP_ID = re.compile(r"[1-9][0-9]*")
STEAM_PATH = re.compile(r"^/(?:agecheck/)?app/([1-9][0-9]*)(?:/|$)")
STEAM_SUFFIX = re.compile(r"\s*[([]steam[)\]]\s*$", re.I)
REGISTRY = Path(__file__).with_name("steam_appid_registry.json")
RECOVERY_STATE = Path("output/steam-appid-recovery.json")


def steam_appids(row):
    """Extract unique AppIDs from actual Steam app URLs, not package links."""
    ids = set()
    for url in row.get("store_urls", "").split("|"):
        try:
            p = urlsplit(url.strip())
            if (p.scheme in {"http", "https"} and p.hostname == "store.steampowered.com"
                    and p.username is None and p.password is None and p.port is None
                    and (match := STEAM_PATH.match(p.path))):
                ids.add(match[1])
        except ValueError:
            continue
    return ids


def read_registry(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    entries = value["entries"]
    if value["version"] != 1 or not isinstance(entries, dict):
        raise ValueError("Invalid Steam AppID registry")
    for key, entry in entries.items():
        if (not APP_ID.fullmatch(key) or not APP_ID.fullmatch(entry["appid"])
                or not all(isinstance(entry[k], str) and entry[k].strip()
                           for k in ("boosteroid_title", "steam_title", "evidence", "source"))):
            raise ValueError(f"Invalid Steam AppID registry entry: {key}")
    return entries


def load_registry():
    state = Path(__file__).resolve().parents[1] / "data" / RECOVERY_STATE
    recovered = read_registry(state) if state.exists() else {}
    return recovered | read_registry(REGISTRY)


def source_platforms(row):
    """Prefer explicit launch platforms; retain legacy store-key fallback."""
    return (row.get("launch_platforms") or row.get("platforms") or "").strip()


def reviewed_entry(row, registry):
    entry = registry.get(row.get("id", row.get("boosteroid_id", "")))
    platform = source_platforms(row).lower()
    if (entry and not steam_appids({"store_urls": row.get("store_urls", row.get("store_url", ""))})
            and (not platform or "steam" in platform)
            and ("steam" in platform or row.get("steam_member") or STEAM_SUFFIX.search(row["title"]))
            and identity_decision(row["title"], entry["boosteroid_title"])[0] == "same_game"):
        return entry
    return None


def resolve_source(row, registry, supplied=None):
    """Return membership, AppID, and provenance. Never choose between URLs."""
    steam = "steam" in source_platforms(row).lower()
    ids = steam_appids(row)
    if ids:
        return (steam, next(iter(ids)), "source_csv_url") if steam and len(ids) == 1 else (
            steam, "", "ambiguous_source_urls" if len(ids) > 1 else "unresolved")
    entry = reviewed_entry(row, registry)
    if entry:
        return True, entry["appid"], "recovered_registry"
    if steam and not row.get("store_urls", "").strip() and supplied and row["id"] in supplied:
        return True, supplied[row["id"]], "user_appid_map"
    return steam, "", "unresolved"


def recovered_offer(record, registry):
    """Derive a public link only from a matching curated AppID and registry record."""
    entry = reviewed_entry(record, registry)
    if (record.get("steam_member") and entry and record.get("steam_appid") == entry["appid"]
            and record.get("api_status") not in {"variant_appid", "appid_redirect"}
            and record.get("content_type") not in {"beta", "demo", "playtest", "dlc"}):
        return entry["appid"]
    return ""
