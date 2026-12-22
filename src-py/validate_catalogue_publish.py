"""Check the exact production HTML before copying it to the public Pages repo."""

import argparse
import hashlib
import html
import json
from pathlib import Path
import re
import time
from urllib.parse import unquote
from urllib.request import Request, urlopen

from generate_catalogue_html import VIEWER_FIELDS, assemble, compact_json
from steam_price_history import history_appid, validate_public_history
from xbox_price_history import validate_public_history as validate_xbox_history
from xbox_metadata import validate_catalogue_metadata
from catalogue_model import SHARED_FIELDS, validate_games
from steam_identity import APP_ID, steam_appids


SITE = "https://djebaz.github.io/boosteroid-catalogue/"
MAX_BYTES = 32 * 1024 * 1024
PAYLOAD = re.compile(r'<script id="catalogue-data" type="application/json">(.*?)</script>', re.S)
PRICE_HISTORY = re.compile(r'<script id="steam-price-history" type="application/json">(.*?)</script>', re.S)
XBOX_HISTORY = re.compile(r'<script id="xbox-price-history" type="application/json">(.*?)</script>', re.S)
PRIVATE_MARKERS = {
    "email address": r"(?<![\w.+-])[\w.+-]{1,64}@[\w.-]{1,253}\.[a-z]{2,24}",
    "local user path": r"(?:[a-z]:)?[\\/]+users[\\/]+[\w.-]+|/home/[\w.-]+|file://",
    "private source repository": r"github\.com[/:]djebaz/list-boosteroid\b",
    "local endpoint": r"https?://(?:localhost|127\.0\.0\.1|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b",
    "credentials in a URL": r"https?://[^/\s@:]+:[^/\s@]+@",
    "sensitive URL parameter": r"[?&](?:access_token|auth_token|api_key|password|sessionid|signature)=",
    "recognizable credential": r"gh[pousr]_[a-z0-9]{30,}|github_pat_[a-z0-9_]{35,}|(?:AKIA|ASIA)[A-Z0-9]{16}|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----|xox[baprs]-[a-z0-9-]{15,}|sk-(?:proj-)?[a-z0-9_-]{20,}|eyJ[a-z0-9_-]{8,}\.eyJ[a-z0-9_-]{8,}\.[a-z0-9_-]{8,}",
}
CHECKS = [(name, re.compile(pattern, re.I | re.ASCII)) for name, pattern in PRIVATE_MARKERS.items()]


def scan(text):
    normalized = unquote(html.unescape(text))
    for label, pattern in CHECKS:
        if pattern.search(normalized):
            raise ValueError(f"Possible private data: {label}. Review the HTML privately.")


def validate(raw):
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Unexpected HTML size.")
    text = raw.decode("utf-8")
    matches = PAYLOAD.findall(text)
    if len(matches) != 1:
        raise ValueError("Expected one embedded catalogue payload.")
    payload = json.loads(matches[0])
    if not isinstance(payload, dict) or type(payload.get("version")) is not int:
        raise ValueError("Invalid catalogue schema.")
    version = payload["version"]
    expected = ({"version", "preview", "fields", "rows"} if version == 2 else
                {"version", "preview", "fields", "entries", "shared_fields", "games"})
    rows = payload.get("rows" if version == 2 else "entries")
    optional = {"recovered_steam", "launch_platforms", "xbox_metadata"} if version == 3 else set()
    if (version not in (2, 3) or not expected <= set(payload) <= expected | optional
            or payload["preview"] is not False
            or payload["fields"] != list(VIEWER_FIELDS)
            or not isinstance(rows, list) or not rows
            or (version == 3 and payload["shared_fields"] != list(SHARED_FIELDS))):
        raise ValueError("Expected the production catalogue schema and nonempty rows.")

    steam_index = VIEWER_FIELDS.index("steam_member")
    for row in rows:
        if not isinstance(row, list) or len(row) != len(VIEWER_FIELDS):
            raise ValueError("Unexpected catalogue row structure.")
        for index, value in enumerate(row):
            if index == steam_index:
                if not isinstance(value, bool):
                    raise ValueError("Unexpected Steam membership field.")
            elif isinstance(value, str):
                scan(value)
            else:
                raise ValueError("Unexpected catalogue field type.")

    records = [dict(zip(VIEWER_FIELDS, row)) for row in rows]
    if version == 3:
        ids = [row["boosteroid_id"] for row in records]
        if (any(not key.isascii() or not key.isdecimal() or int(key) <= 0
                or str(int(key)) != key for key in ids) or len(set(ids)) != len(ids)):
            raise ValueError("Invalid entry identities.")
        recovered = payload.get("recovered_steam", {})
        by_id = dict(zip(ids, records))
        platforms = payload.get("launch_platforms", {})
        if not isinstance(platforms, dict) or any(
                key not in by_id or not isinstance(names, str) or not names
                for key, names in platforms.items()):
            raise ValueError("Invalid launch-platform metadata.")
        for entry_id, names in platforms.items():
            scan(names)
            by_id[entry_id]["launch_platforms"] = names
        if not isinstance(recovered, dict) or any(
                key not in by_id or not isinstance(appid, str) or not APP_ID.fullmatch(appid)
                or not by_id[key]["steam_member"]
                or steam_appids({"store_urls": by_id[key]["store_url"]})
                or by_id[key]["content_type"] in {"beta", "demo", "playtest", "dlc"}
                for key, appid in recovered.items()):
            raise ValueError("Invalid recovered Steam storefront reference.")
        for key, appid in recovered.items():
            by_id[key]["recovered_appid"] = appid
        validate_games(records, payload["games"])

    history_matches = PRICE_HISTORY.findall(text)
    if len(history_matches) != 1:
        raise ValueError("Expected one embedded Steam price history block.")
    history = json.loads(history_matches[0])
    validate_public_history(history, {history_appid(record) for record in records})
    for record in records:
        appid = history_appid(record)
        if appid in history and record["price_current"] and record["currency"] == "EUR":
            # The history block must be for the same offer, not an unrelated price.
            point = history[appid][-1]
            initial, final, discount, permanent_free = point[1:]
            if (record["price_current"] != f"{final // 100}.{final % 100:02d}"
                    or record["price_original"] != f"{initial // 100}.{initial % 100:02d}"
                    or record["discount_percent"] != str(discount)
                    or record["is_free"] != str(permanent_free).lower()):
                raise ValueError("Latest Steam history price differs from the catalogue offer.")
    xbox_matches = XBOX_HISTORY.findall(text)
    if len(xbox_matches) != 1:
        raise ValueError("Expected one embedded Xbox price history block.")
    xbox_history = json.loads(xbox_matches[0])
    validate_xbox_history(xbox_history, records)
    if "xbox_metadata" in payload:
        validate_catalogue_metadata(payload["xbox_metadata"], xbox_history)
        for row in payload["xbox_metadata"].values():
            for value in row["fields"].values():
                for part in value if isinstance(value, list) else [value]:
                    scan(part)
    if assemble(compact_json(payload), compact_json(history), compact_json(xbox_history)) != raw:
        raise ValueError("HTML does not match the current trusted viewer template.")
    scan(PAYLOAD.sub("", text))


def verify_live(expected, *, attempts=26, interval=15):
    digest = hashlib.sha256(expected).hexdigest()
    request = Request(f"{SITE}?verify={digest}", headers={"Cache-Control": "no-cache"})
    for attempt in range(attempts):
        try:
            with urlopen(request, timeout=5) as response:
                if response.status == 200 and response.geturl().split("?", 1)[0] == SITE:
                    if response.read(len(expected) + 1) == expected:
                        return digest
        except OSError:
            pass
        if attempt + 1 < attempts:
            time.sleep(interval)
    raise ValueError("Pages did not serve the expected HTML within the verification window.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--verify-live", action="store_true")
    args = parser.parse_args()
    try:
        if not args.html.is_file() or args.html.is_symlink() or args.html.stat().st_size > MAX_BYTES:
            raise ValueError("Expected a bounded, regular HTML file.")
        raw = args.html.read_bytes()
        if args.verify_live:
            print(f"Verified deployed HTML (SHA-256 {verify_live(raw)}).")
        else:
            validate(raw)
            print(f"Validated production HTML (SHA-256 {hashlib.sha256(raw).hexdigest()}).")
    except (UnicodeError, json.JSONDecodeError):
        parser.exit(1, "Invalid HTML encoding or embedded JSON.\n")
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    except OSError:
        parser.exit(1, "Could not read the HTML or viewer template.\n")


if __name__ == "__main__":
    main()
