"""Extend the Steam AppID registry using bounded, keyless identity-first discovery."""
import argparse
import json
from pathlib import Path

from steam_appid_resolution_poc import (
    STORE, Steam, api_evidence, decide, discovery, variant, write_new,
)
from audit_cross_store_matches import source_rows
from steam_identity import RECOVERY_STATE, STEAM_SUFFIX, load_registry, read_registry, source_platforms, steam_appids
from fetch_steam_appdetails import write_json


def eligible(row, registry):
    platform = source_platforms(row).lower()
    return (row["id"] not in registry and not steam_appids(row)
            and ("steam" in platform or (not platform and STEAM_SUFFIX.search(row["title"])))
            and not variant(row["title"]))


def recover(rows, registry, api):
    results = {}
    for row in rows:
        key = row["id"]
        if not eligible(row, registry):
            continue
        terms = discovery(row, api)
        candidates, incomplete = api_evidence(row, terms, api.searches, api.details)
        decision = decide(row, candidates, "identity_first", incomplete)
        results[key] = {"decision": decision, "candidates": candidates}
        if decision["status"] == "automatic":
            appid = decision["appid"]
            detail = api.details[appid]
            registry[key] = {
                "appid": appid, "boosteroid_title": row["title"], "steam_title": detail["title"],
                "source": "steam_identity_first",
                "evidence": f"{STORE}/app/{appid}/|{STORE}/api/appdetails/?appids={appid}&cc=fr&l=english",
            }
    return results


def main():
    import sys
    if sys.argv[1:] == ["--incremental"]:
        state = Path("data") / RECOVERY_STATE
        previous = read_registry(state) if state.exists() else {}
        cursor = json.loads(state.read_text(encoding="utf-8")).get("cursor", 0) if state.exists() else 0
        registry = load_registry()
        rows = [r for r in source_rows(Path("data/input/boosteroid-catalogue.csv")).values()
                if eligible(r, registry)]
        rows.sort(key=lambda r: (int(r["id"]) <= cursor, int(r["id"])))
        if rows:
            api = Steam(rate=30, budget=12)
            for row in rows[:8]:
                if api.stop or sum(api.calls.values()) >= api.budget:
                    break
                recover([row], registry, api)
                cursor = int(row["id"])
                if row["id"] in registry:
                    previous[row["id"]] = registry[row["id"]]
            state.parent.mkdir(parents=True, exist_ok=True)
            write_json(state, {"version": 1, "cursor": cursor, "entries": previous})
            print(json.dumps({"steam_recovery_requests": api.calls, "errors": api.errors}))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path, help="New registry file to review before promoting")
    parser.add_argument("ids", nargs="+", help="Up to 30 explicit Boosteroid IDs")
    args = parser.parse_args()
    if args.output.exists() or not 1 <= len(set(args.ids)) == len(args.ids) <= 30:
        parser.error("Use a new output file and 1–30 distinct Boosteroid IDs")
    rows = source_rows(args.snapshot)
    if any(key not in rows for key in args.ids):
        parser.error("Unknown Boosteroid ID")
    registry = load_registry()
    api = Steam(rate=30, budget=120)
    results = recover((rows[key] for key in args.ids), registry, api)
    write_new(args.output, {"version": 1, "entries": registry})
    print(json.dumps({"calls": api.calls, "errors": api.errors, "rows": results}, ensure_ascii=True))


if __name__ == "__main__":
    main()
