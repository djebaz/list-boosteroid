"""Generate the standalone Boosteroid catalogue from curated CSVs, or a review fixture."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import tempfile
import time

from enrich_boosteroid_csv import FIELDS, LEGACY_FIELDS, PREVIOUS_FIELDS
from game_identity import assign_groups, group_ids
from catalogue_model import SHARED_FIELDS, resolve_games
from steam_price_history import load_state, public_history
from xbox_price_history import load_state as load_xbox_state, public_history as public_xbox_history
from steam_identity import load_registry, recovered_offer
from xbox_metadata import project, validate_catalogue_metadata

ROOT = Path(__file__).resolve().parent
ASSET_ROOT = ROOT / "html-template"
FIXTURE = ROOT.parent / "tests" / "fixtures" / "catalogue.json"
OUTPUT_DIR = ROOT.parent / "data" / "output"
OUTPUT = OUTPUT_DIR / "boosteroid-catalogue.html"
PREVIEW_OUTPUT = OUTPUT_DIR / "boosteroid-viewer-preview.html"
FULL_NAME = "boosteroid-curated.csv"
STEAM_NAME = "boosteroid-only_steam_curated.csv"
# Keep the stable Boosteroid identity and every user-facing field. Technical-only
# CSV fields remain authoritative in the unchanged CSVs, not in the HTML payload.
VIEWER_FIELDS = (
    "boosteroid_id",
    "boosteroid_collection",
    "title",
    "store_url",
    "developer",
    "publisher",
    "short_description",
    "long_description",
    "boosteroid_genres",
    "steam_genres",
    "steam_categories",
    "steam_tags",
    "content_type",
    "single_player",
    "multiplayer",
    "coop",
    "pvp",
    "local_multiplayer",
    "online_multiplayer",
    "split_screen",
    "controller_support",
    "age_rating",
    "content_warnings",
    "is_free",
    "availability",
    "price_original",
    "price_current",
    "currency",
    "discount_percent",
    "release_date",
    "coming_soon",
    "metacritic_score",
    "recommendations_count",
    "dlc_count",
    "cover_image",
    "steam_member",
    "game_group_id",
)
assert len(VIEWER_FIELDS) == 37
ASSETS = {
    "@@VIEWER_CSS@@": "viewer.css",
    "@@CATALOGUE_JSON@@": None,
    "@@STEAM_PRICE_HISTORY@@": None,
    "@@XBOX_PRICE_HISTORY@@": None,
    "@@VIEWER_JS@@": "viewer.js",
}


def read_text(path: Path) -> str:
    """Read UTF-8 source without changing its line endings."""
    return path.read_bytes().decode("utf-8")


def read_curated(path: Path, *, include_schema=False):
    """Read and validate the authoritative curated schema and unique IDs."""
    records = {}
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Expected a regular CSV: {path}")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";", strict=True)
        if reader.fieldnames not in (FIELDS, PREVIOUS_FIELDS, LEGACY_FIELDS):
            raise ValueError(f"Unexpected curated headers: {path}")
        schema = len(reader.fieldnames)
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"Malformed CSV row {reader.line_num}: {path}")
            key = row["boosteroid_id"]
            if not key.isascii() or not key.isdecimal() or int(key) <= 0 or str(int(key)) != key or not row["title"].strip():
                raise ValueError(f"Invalid game identity at row {reader.line_num}: {path}")
            if key in records:
                raise ValueError(f"Duplicate Boosteroid ID {key}: {path}")
            row.setdefault('game_group_id', '')
            row.setdefault('launch_platforms', '')
            records[key] = row
    if not records:
        raise ValueError(f"Empty curated CSV: {path}")
    return (records, schema) if include_schema else records


def load_catalogue(directory: Path) -> list:
    """Join the Steam subset by Boosteroid identity without duplicating metadata."""
    full, full_legacy = read_curated(directory / FULL_NAME, include_schema=True)
    steam, steam_legacy = read_curated(directory / STEAM_NAME, include_schema=True)
    if full_legacy != steam_legacy:
        raise ValueError('Curated CSV schema versions differ')
    for key, row in steam.items():
        if key not in full or row != full[key]:
            raise ValueError(f"Steam row {key} does not match the full catalogue")
    expected = group_ids(full.values())
    if full_legacy != len(LEGACY_FIELDS) and any(row['game_group_id'] != expected.get(key, '')
                               for key, row in full.items()):
        raise ValueError('Curated group identifier does not match the current identity rules')
    records = [dict(row, steam_member=key in steam) for key, row in full.items()]
    assign_groups(records)  # Legacy 42-column snapshots can build immediately.
    return records


def load_fixture() -> list:
    """Read the real-data fixture used only for explicit preview builds."""
    records = json.loads(read_text(FIXTURE))
    if not isinstance(records, list) or not records:
        raise ValueError("Catalogue fixture must be a non-empty array")
    for row in records:
        row.setdefault('launch_platforms', '')
    assign_groups(records)
    return records


def compact_json(value) -> str:
    """Serialize compact UTF-8 JSON that cannot close its enclosing script."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")


def encode_catalogue(records: list, preview: bool = False, *, with_metrics=False):
    """Encode v3 positional entries and precomputed game references."""
    rows = []
    for row in records:
        if not isinstance(row, dict) or any(k not in row for k in VIEWER_FIELDS):
            raise ValueError("Missing viewer field")
        if not isinstance(row["steam_member"], bool) or any(not isinstance(row[k], str) for k in VIEWER_FIELDS if k != "steam_member"):
            raise ValueError("Unexpected viewer field type")
        rows.append([row[k] for k in VIEWER_FIELDS])
    registry = load_registry()
    recovered = {row["boosteroid_id"]: appid for row in records
                 if (appid := recovered_offer(row, registry))}
    games, metrics = resolve_games([dict(row, recovered_appid=recovered.get(row["boosteroid_id"], ""))
                                   for row in records])
    payload = {"version": 3, "preview": preview, "fields": list(VIEWER_FIELDS),
               "entries": rows, "shared_fields": list(SHARED_FIELDS), "games": games}
    if recovered:
        payload["recovered_steam"] = recovered
    platforms = {row["boosteroid_id"]: row["launch_platforms"] for row in records
                 if row.get("launch_platforms")}
    if platforms:
        payload["launch_platforms"] = platforms
    return (payload, metrics) if with_metrics else payload


def assemble(payload: str, history: str = "{}", xbox_history: str = "{}") -> bytes:
    """Embed the payload and assets in the single deterministic HTML document."""
    template = read_text(ASSET_ROOT / "template.html")
    values = {marker: read_text(ASSET_ROOT / name) for marker, name in ASSETS.items() if name is not None}
    values.update({"@@CATALOGUE_JSON@@": payload, "@@STEAM_PRICE_HISTORY@@": history,
                   "@@XBOX_PRICE_HISTORY@@": xbox_history})
    for marker in ASSETS:
        if template.count(marker) != 1:
            raise ValueError(f"Expected exactly one occurrence of {marker}")
    for marker, tag in (("@@VIEWER_CSS@@", "style"), ("@@VIEWER_JS@@", "script")):
        if re.search(r"</" + tag + r"(?=[\s/>])", values[marker], re.IGNORECASE):
            raise ValueError(f"Unsafe closing tag in {ASSETS[marker]}")
    pattern = "|".join(re.escape(marker) for marker in ASSETS)
    return re.sub(pattern, lambda match: values[match.group()], template).encode("utf-8")


def build(records: list, preview: bool = False, *, include_payload=False, steam_price_state=None,
          xbox_price_state=None, xbox_metadata=None) -> tuple:
    """Return HTML bytes and reproducible payload-size measurements."""
    xbox_history = {} if xbox_price_state is None else public_xbox_history(records, xbox_price_state)
    if xbox_metadata and not preview:
        if xbox_price_state is None:
            raise ValueError("Microsoft metadata without verified offers is private-preview only.")
        validate_catalogue_metadata(xbox_metadata, xbox_history)
    encoded, coverage = encode_catalogue(records, preview, with_metrics=True)
    if xbox_metadata:
        encoded["xbox_metadata"] = xbox_metadata
    payload = compact_json(encoded)
    v2_bytes = len(compact_json({"version": 2, "preview": preview,
                                "fields": encoded["fields"], "rows": encoded["entries"]}).encode("utf-8"))
    legacy_bytes = len(compact_json(records).encode("utf-8"))
    payload_bytes = len(payload.encode("utf-8"))
    recovered = encoded.get("recovered_steam", {})
    history_records = [dict(row, recovered_appid=recovered.get(row["boosteroid_id"], "")) for row in records]
    history = {} if preview or steam_price_state is None else public_history(history_records, steam_price_state)
    history_json = compact_json(history)
    xbox_json = compact_json(xbox_history)
    html = assemble(payload, history_json, xbox_json)
    metrics = {
        "rows": len(records),
        "steam_rows": sum(row["steam_member"] for row in records),
        "multi_store_groups": len({r["game_group_id"] for r in records if r["game_group_id"]}),
        "grouped_rows": sum(bool(r["game_group_id"]) for r in records),
        "legacy_json_bytes": legacy_bytes,
        "compact_json_bytes": payload_bytes,
        "v2_json_bytes": v2_bytes,
        "v3_index_overhead_bytes": payload_bytes - v2_bytes,
        **coverage,
        "json_reduction_percent": round(100 * (1 - payload_bytes / legacy_bytes), 2),
        "html_bytes": len(html),
        "steam_price_history_apps": len(history),
        "steam_price_history_bytes": len(history_json.encode("utf-8")),
        "xbox_metadata_entries": len(xbox_metadata or {}),
        "xbox_price_history_entries": len(xbox_history),
        "xbox_price_history_bytes": len(xbox_json.encode("utf-8")),
        "sha256": hashlib.sha256(html).hexdigest(),
    }
    return (html, metrics, payload.encode("utf-8")) if include_payload else (html, metrics)


def write_if_changed(path: Path, content: bytes) -> None:
    """Replace output atomically only after a successful complete build."""
    if path.is_file() and path.read_bytes() == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def main() -> int:
    """Generate full catalogue by default; require an explicit fixture flag."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Build the ten-record fixture locally")
    parser.add_argument("--input-dir", type=Path, default=OUTPUT_DIR, help="Directory containing both curated CSVs")
    parser.add_argument("--output", type=Path, help="Override the standalone HTML destination")
    parser.add_argument("--json-output", type=Path, help="Override the standalone compact JSON destination (default: HTML sibling)")
    parser.add_argument("--check", action="store_true", help="Verify existing HTML and JSON without writing")
    parser.add_argument("--metrics", type=Path, help="Write separate JSON build metrics (not embedded in HTML)")
    parser.add_argument("--steam-price-state", type=Path, help="Embed verified Steam price observations in the HTML only")
    parser.add_argument("--xbox-price-state", type=Path, help="Embed verified Microsoft Store PC offers and history in the HTML")
    parser.add_argument("--xbox-metadata-cache", type=Path, help="Read normalized Xbox metadata without making requests")
    args = parser.parse_args()
    if args.xbox_metadata_cache and not args.xbox_price_state:
        parser.error("--xbox-metadata-cache requires --xbox-price-state")
    preview = args.preview
    output = args.output or (PREVIEW_OUTPUT if preview else OUTPUT)
    json_output = args.json_output or output.with_suffix(".json")
    destinations = [output, json_output] + ([args.metrics] if args.metrics else [])
    paths = destinations + [path for path in (args.steam_price_state, args.xbox_price_state, args.xbox_metadata_cache) if path is not None]
    if len({path.resolve() for path in paths}) != len(paths):
        parser.error("HTML, JSON, metrics and price states must use different paths")
    started = time.perf_counter()
    records = load_fixture() if preview else load_catalogue(args.input_dir)
    price_state = None if preview or args.steam_price_state is None else load_state(args.steam_price_state)
    xbox_state = load_xbox_state(args.xbox_price_state) if args.xbox_price_state is not None else None
    overlay = None
    if args.xbox_metadata_cache:
        from refresh_xbox_metadata import read_optional_cache, xbox_bindings
        from validate_catalogue_publish import scan
        cache = read_optional_cache(args.xbox_metadata_cache)
        bindings = xbox_bindings(records, xbox_state)
        overlay, _ = project([row for row in records if row["boosteroid_id"] in bindings], bindings, cache)
        # A provider field rejected by the public safety checks must not block Steam.
        for bid, row in list(overlay.items()):
            fields = {}
            for field, value in row["fields"].items():
                try:
                    for part in value if isinstance(value, list) else [value]:
                        scan(part)
                except ValueError:
                    continue
                fields[field] = value
            if fields:
                row["fields"] = fields
            else:
                del overlay[bid]
    result, metrics, json_bytes = build(records, preview, include_payload=True,
                                        steam_price_state=price_state, xbox_price_state=xbox_state,
                                        xbox_metadata=overlay)
    metrics["json_sha256"] = hashlib.sha256(json_bytes).hexdigest()
    metrics["generation_seconds"] = round(time.perf_counter() - started, 4)
    if args.check:
        for path, content in ((output, result), (json_output, json_bytes)):
            if not path.is_file() or path.read_bytes() != content:
                print(f"Output differs: {path}")
                return 1
    else:
        write_if_changed(output, result)
        write_if_changed(json_output, json_bytes)
    if args.metrics:
        write_if_changed(args.metrics, (json.dumps(metrics, indent=2) + "\n").encode("utf-8"))
    print(json.dumps(metrics))
    print(f"Catalogue ready: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
