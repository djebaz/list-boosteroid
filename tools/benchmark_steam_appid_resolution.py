"""Build the masked research cohort and replay the recorded responses offline."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import time

from steam_appid_resolution_poc import (
    STRATEGIES, Steam, api_evidence, compare, decide, discovery, local_decision,
    normalized, projected_details, steam_appids, trusted_resolution, variant, write_new,
)
from audit_cross_store_matches import VARIANT, fingerprint, source_rows
from game_identity import EDITION, title_numbers


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def cache_item(cache, appid):
    path = cache / "raw" / (appid + ".json")
    return projected_details(read(path), appid) if path.is_file() else {"status": "missing_cache"}


def rank(row):
    return hashlib.sha256(("steam-resolver-v2:" + row["id"]).encode()).hexdigest()


def local_evidence(targets, rows, cache):
    """Index the optional warm cache and independently visible catalogue donors."""
    masked = {target["id"] for target in targets}
    keys = {normalized(target["title"]) for target in targets}
    lookup = defaultdict(dict)
    if cache and read(cache / "cache-locale.json") != {"country": "fr", "language": "english"}:
        raise ValueError("Local cache must be English/France")
    for path in (sorted((cache / "raw").glob("*.json")) if cache else ()):
        if not path.stem.isascii() or not path.stem.isdecimal():
            continue
        data = cache_item(cache, path.stem)
        key = normalized(data.get("title", ""))
        if key in keys and data.get("appid") == path.stem and data.get("type") == "game":
            lookup[key][path.stem] = {"title": data["title"], "details": data, "donors": []}
    for row in rows.values():
        key, ids = normalized(row["title"]), steam_appids(row)
        if row["id"] in masked or key not in keys or len(ids) != 1:
            continue
        appid = next(iter(ids))
        if appid not in lookup[key]:
            detailed = cache_item(cache, appid) if cache else {"status": "missing_cache"}
            lookup[key][appid] = {"title": row["title"], "details": detailed, "donors": []}
        lookup[key][appid]["donors"].append(
            {"id": row["id"], "fingerprint": fingerprint(row, row, appid)})
    return {t["id"]: lookup[normalized(t["title"])] for t in targets if normalized(t["title"]) in lookup}


def prepare(args):
    with args.reference.open(encoding="utf-8-sig", newline="") as stream:
        original = list(csv.DictReader(stream))
    rows = source_rows(args.snapshot)
    if read(args.cache / "cache-locale.json") != {"country": "fr", "language": "english"}:
        raise ValueError("Reference cache must be English/France")
    original_ids = {row["boosteroid_id"] for row in original}
    reserved_apps = {row["steam_app_id"] for row in original}
    reserved_titles = {normalized(row["boosteroid_title"]) for row in original}
    by_title = defaultdict(set)
    by_app = defaultdict(list)
    cache = {}

    def detail(appid):
        if appid not in cache:
            cache[appid] = cache_item(args.cache, appid)
        return cache[appid]

    for row in rows.values():
        ids = steam_appids(row)
        by_title[normalized(row["title"])].update(ids)
        if len(ids) == 1 and "steam" in row["platforms"].casefold():
            by_app[next(iter(ids))].append(row)
    eligible = defaultdict(list)
    questionable = []
    audit_counts = Counter()
    for appid, aliases in by_app.items():
        if appid in reserved_apps:
            continue
        d = detail(appid)
        for row in sorted(aliases, key=rank):
            key = normalized(row["title"])
            if row["id"] in original_ids or key in reserved_titles:
                continue
            comparison = compare(row, appid, row["title"], d)
            flags = []
            if comparison["identity"] != "same_game":
                flags.append("cache_title_not_same")
            if d.get("type") != "game" or d.get("appid") != appid:
                flags.append("cache_not_verified_game")
            if len(by_title[key]) != 1:
                flags.append("conflicting_source_appids")
            if variant(row["title"]):
                flags.append("source_variant")
            if "no_company_corroboration" in comparison["reasons"]:
                flags.append("no_company_corroboration")
            if flags:
                audit_counts.update(flags)
                if d.get("status") == "ok" or variant(row["title"]):
                    questionable.append((row, appid, flags, comparison))
                continue
            kind = ("edition" if EDITION.search(key) else "numbered" if any(title_numbers(row["title"])) else "ordinary")
            eligible[kind].append((row, appid, comparison))
            break
    chosen = []
    for kind, count in (("edition", 24), ("numbered", 76), ("ordinary", 150)):
        bucket = sorted(eligible[kind], key=lambda item: rank(item[0]))
        if len(bucket) < count:
            raise ValueError(f"{kind}: need {count}, found {len(bucket)}")
        chosen.extend((row, appid, "holdout_" + kind, comparison) for row, appid, comparison in bucket[:count])
    targets, references = [], {}

    def add(row, appid, stratum, state, audit=None):
        target = {f: row[f] for f in ("id", "title", "developer", "publisher")}
        if row["id"] in references:
            raise ValueError("Duplicate benchmark ID")
        targets.append(target)
        references[row["id"]] = {"appid": appid, "stratum": stratum, "state": state, "audit": audit}

    for r in original:
        row = rows[r["boosteroid_id"]]
        if row["title"] != r["boosteroid_title"] or row["store_urls"].strip():
            raise ValueError("Original benchmark no longer matches snapshot")
        add(row, r["steam_app_id"], "original", r["match_status"])
    for row, appid, kind, comparison in sorted(chosen, key=lambda item: rank(item[0])):
        add(row, appid, kind, "verified", comparison)

    # Real counterexamples are included in traffic/decisions but not presented
    # as known positives. Prefer actual variant examples before title conflicts.
    chosen_apps = {a for _, a, _, _ in chosen}
    queue = sorted(questionable, key=lambda q: (
        not bool(VARIANT.search(normalized(q[0]["title"]))), rank(q[0])))
    for row, appid, flags, comparison in queue:
        if appid in chosen_apps or row["id"] in references:
            continue
        add(row, appid, "quarantine", "unscored", {"flags": flags, "comparison": comparison})
        chosen_apps.add(appid)
        if sum(r["state"] == "unscored" for r in references.values()) == 12:
            break

    local = local_evidence(targets, rows, args.cache)
    base = args.directory
    base.mkdir(exist_ok=True, parents=True)
    write_new(base / "targets.json", targets)
    write_new(base / "references.json", {
        "snapshot_sha256": hashlib.sha256(args.snapshot.read_bytes()).hexdigest(),
        "screening_flags": dict(audit_counts), "eligible_by_stratum": {k: len(v) for k, v in eligible.items()},
        "rows": references})
    write_new(base / "local-evidence.json", local)
    print("prepared", len(targets), Counter(r["stratum"] for r in references.values()), "local evidence for", len(local))


def replay(args):
    recorded = read(args.capture)
    refs = read(args.references)["rows"]
    local = read(args.local)
    evidence, table = {}, {}
    started = time.monotonic()
    for target in recorded["targets"]:
        key = target["id"]
        terms = recorded["terms"][key]
        api, incomplete = api_evidence(target, terms, recorded["search"], recorded["details"])
        donors = local.get(key, {})
        local_results = [dict(compare(target, appid, d["title"], d["details"]), donors=d["donors"])
                         for appid, d in sorted(donors.items())]
        decisions = {"cold": {}, "assisted": {}}
        for strategy in STRATEGIES:
            cold = decide(target, api, strategy, incomplete)
            decisions["cold"][strategy] = cold
            # Evaluates local-first using the exact same captured API fallback.
            # An ambiguous local tier cannot be converted into a silent acceptance.
            decisions["assisted"][strategy] = (local_decision(target, local_results, strategy)
                                               or dict(cold, tier="api_replay"))
        evidence[key] = {"api_candidates": api, "local_candidates": local_results, "decisions": decisions}

    for mode in ("cold", "assisted"):
        table[mode] = {}
        for strategy in STRATEGIES:
            stats = defaultdict(Counter)
            for key, entry in evidence.items():
                ref = refs[key]
                decision = entry["decisions"][mode][strategy]
                cohort = ref["stratum"]
                scope = ("all", cohort, "holdout") if cohort.startswith("holdout_") else ("all", cohort)
                for label in scope:
                    s = stats[label]
                    s["rows"] += 1
                    s[decision["status"]] += 1
                    s["reference_verified"] += ref["state"] == "verified"
                    if mode == "assisted":
                        s["local_decisions"] += decision["tier"] == "local_catalogue_cache"
                    if decision["status"] == "automatic":
                        group = ("unscored_accepted" if ref["state"] == "unscored" else
                                 "correct" if ref["state"] == "verified" and ref["appid"] == decision["appid"] else "incorrect")
                        s[group] += 1
            table[mode][strategy] = {}
            for cohort, counts in stats.items():
                scored = counts["correct"] + counts["incorrect"]
                table[mode][strategy][cohort] = dict(counts,
                    precision=counts["correct"] / scored if scored else None,
                    coverage=counts["correct"] / counts["reference_verified"] if counts["reference_verified"] else None)
    write_new(args.output, {"capture_metrics": recorded["metrics"],
                           "replay_seconds": round(time.monotonic() - started, 3),
                           "replay_requests": 0, "metrics": table, "evidence": evidence})
    for mode, strategies in table.items():
        for name, result in strategies.items():
            print(mode, name, result["all"])


def resolve_one(args):
    """Exercise priority tiers explicitly, separate from the blind benchmark."""
    rows = source_rows(args.snapshot)
    row = rows[args.id]
    reviewed = None
    if args.reviewed:
        with args.reviewed.open(encoding="utf-8-sig", newline="") as stream:
            matches = [r for r in csv.DictReader(stream) if r["boosteroid_id"] == args.id]
        if len(matches) > 1:
            raise ValueError("Duplicate reviewed mapping")
        reviewed = matches[0] if matches else None
    result = trusted_resolution(row, reviewed)
    candidates = []
    api = Steam(30, 20)
    if result is None:
        local = local_evidence([row], rows, args.cache).get(args.id, {})
        if args.live:
            for appid, candidate in local.items():
                if candidate["details"]["status"] == "missing_cache":
                    candidate["details"] = api.detail(appid)
        candidates = [dict(compare(row, appid, d["title"], d["details"]), donors=d["donors"])
                      for appid, d in sorted(local.items())]
        result = local_decision(row, candidates, args.strategy)
    if result is None and args.live:
        terms = discovery(row, api)
        candidates, incomplete = api_evidence(row, terms, api.searches, api.details)
        result = dict(decide(row, candidates, args.strategy, incomplete), tier="api")
    print(json.dumps({"decision": result or {"status": "unresolved", "reason": "live_disabled"},
                      "candidates": candidates, "calls": dict(api.calls), "errors": dict(api.errors)},
                     ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(required=True)
    build = sub.add_parser("prepare")
    run = sub.add_parser("replay")
    index = sub.add_parser("local")
    resolve = sub.add_parser("resolve")
    for name in ("snapshot", "cache", "reference", "directory"):
        build.add_argument(name, type=Path)
    for name in ("capture", "references", "local", "output"):
        run.add_argument(name, type=Path)
    for name in ("targets", "snapshot", "cache", "output"):
        index.add_argument(name, type=Path)
    build.set_defaults(action=prepare)
    run.set_defaults(action=replay)
    index.set_defaults(action=lambda a: write_new(
        a.output, local_evidence(read(a.targets), source_rows(a.snapshot), a.cache)))
    resolve.add_argument("snapshot", type=Path)
    resolve.add_argument("id")
    resolve.add_argument("--reviewed", type=Path)
    resolve.add_argument("--cache", type=Path)
    resolve.add_argument("--live", action="store_true")
    resolve.add_argument("--strategy", choices=STRATEGIES, default="strict")
    resolve.set_defaults(action=resolve_one)
    args = parser.parse_args()
    args.action(args)


if __name__ == "__main__":
    main()
