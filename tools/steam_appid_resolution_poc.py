"""Research-only Steam Store resolver; never reads or writes production caches."""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import time
import unicodedata
from urllib.parse import urlencode
from urllib.request import urlopen


STORE = "https://store.steampowered.com"
SUFFIX = re.compile(r"\s*\(steam\)\s*$", re.I)


def normalize(value):
    value = unicodedata.normalize("NFKC", re.sub("[®™©]", "", value)).casefold()
    value = re.sub("['’‘]", "", value.replace("&", " and "))
    return " ".join(re.findall(r"[^\W_]+", value, re.UNICODE))


def companies(values):
    return {re.sub(r" (?:llc|inc|ltd|limited|a s)$", "", normalize(v))
            for v in values if v.strip()}


def near(a, b):
    return a.startswith(b + " ") or b.startswith(a + " ")


class Store:
    def __init__(self):
        self.calls = Counter()
        self.errors = Counter()
        self.details = {}
        self.last = None

    def request(self, endpoint, **params):
        if self.last is not None:
            time.sleep(max(0, 0.4 - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        self.calls[endpoint] += 1
        query = urlencode(dict(params, cc="fr", l="english"))
        try:
            with urlopen(f"{STORE}/api/{endpoint}/?{query}", timeout=10) as response:
                return json.load(response)
        except (OSError, ValueError) as exc:
            self.errors[f"{endpoint}:{getattr(exc, 'code', type(exc).__name__)}"] += 1
            return None

    def detail(self, app_id):
        if app_id not in self.details:
            payload = self.request("appdetails", appids=app_id)
            entry = payload.get(str(app_id)) if isinstance(payload, dict) else None
            self.details[app_id] = (
                entry.get("data") if isinstance(entry, dict)
                and entry.get("success") is True else None
            )
        return self.details[app_id]


def resolve(row, api):
    title = SUFFIX.sub("", row["title"])
    key = normalize(title)
    output = {"boosteroid_id": row["id"], "boosteroid_title": row["title"],
              "decision": "unresolved", "accepted_app_id": None, "candidates": []}
    if re.fullmatch(r"(?:steam )?next fest .*20\d\d(?: edition)?", key):
        return dict(output, decision="not_applicable", reason="festival, not a game")
    items = {}
    search_failed = False
    for term in dict.fromkeys((title, key)):
        found = api.request("storesearch", term=term)
        if not isinstance(found, dict) or not isinstance(found.get("items"), list):
            search_failed = True
            continue
        for item in found["items"]:
            if (isinstance(item, dict) and item.get("type") == "app"
                    and type(item.get("id")) is int and item["id"] > 0
                    and isinstance(item.get("name"), str)):
                items.setdefault(item["id"], item["name"])
        if any(normalize(name) == key for name in items.values()):
            break

    exact, accepted, rejected = [], [], []
    expected = [companies(row[field].split(",")) for field in ("developer", "publisher")]
    for app_id, name in sorted(items.items()):
        candidate_key = normalize(name)
        if not candidate_key or not (candidate_key == key or near(key, candidate_key)):
            continue
        result = {"app_id": app_id, "search_title": name}
        output["candidates"].append(result)
        if candidate_key != key:
            result["check"] = "title_variant_not_accepted"
            continue
        exact.append(app_id)
        data = api.detail(app_id)
        if not isinstance(data, dict):
            result["check"] = "details_unavailable"
            continue
        result.update(details_title=data.get("name"), product_type=data.get("type"),
                      is_free=data.get("is_free"), has_price=bool(data.get("price_overview")))
        if (data.get("steam_appid") != app_id or data.get("type") != "game"
                or normalize(data.get("name") or "") != key):
            result["check"] = "rejected_identity_or_type"
            rejected.append(app_id)
            continue
        actual = [companies(data.get(field) or []) for field in ("developers", "publishers")]
        overlap = [bool(a & b) for a, b in zip(expected, actual)]
        conflict = any(a and b and not hit for a, b, hit in zip(expected, actual, overlap))
        result["check"] = "company_review" if conflict or not any(overlap) else "passes"
        if result["check"] == "passes":
            accepted.append(app_id)
    if len(accepted) == 1 and len(exact) - len(rejected) == 1 and not search_failed:
        app_id = accepted[0]
        return dict(output, decision="automatic", accepted_app_id=app_id,
                    steam_url=f"{STORE}/app/{app_id}/", reason="unique validated exact match")
    if len(exact) > len(rejected) or any(c["app_id"] not in exact for c in output["candidates"]):
        return dict(output, decision="manual_review", reason="variant, conflicting, or incomplete evidence")
    if exact and not search_failed:
        return dict(output, decision="rejected", reason="all exact candidates fail identity/type checks")
    return dict(output, reason="search unavailable or no comparable app" if search_failed
                else "no comparable app surfaced in store search")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path, help="New research JSON file (must not exist)")
    parser.add_argument("--reference", type=Path, help="Reviewed CSV, scoring only")
    args = parser.parse_args()
    if args.output.exists() or args.output.parent.resolve() == args.snapshot.parent.resolve():
        parser.error("use a new output file in a separate research directory")
    raw = args.snapshot.read_bytes()
    source = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";")
    rows = [r for r in source if SUFFIX.search(r["title"]) and not r["store_urls"].strip()]
    api = Store()
    started = time.monotonic()
    results = [resolve(row, api) for row in rows]
    metrics = dict(seconds=round(time.monotonic() - started, 3), calls=dict(api.calls),
                   errors=dict(api.errors), decisions=dict(Counter(r["decision"] for r in results)))
    if args.reference:
        with args.reference.open(encoding="utf-8-sig", newline="") as stream:
            reference = {r["boosteroid_id"]: r for r in csv.DictReader(stream)}
        if reference.keys() != {r["boosteroid_id"] for r in results}:
            parser.error("reference IDs must equal snapshot cohort")
        verified = {k: int(r["steam_app_id"]) for k, r in reference.items()
                    if r["match_status"] == "verified"}
        predicted = {r["boosteroid_id"]: r["accepted_app_id"] for r in results
                     if r["decision"] == "automatic"}
        correct = sum(verified.get(k) == v for k, v in predicted.items())
        metrics.update(reference_verified=len(verified), correct=correct,
                       incorrect_verified=sum(k in verified and verified[k] != v for k, v in predicted.items()),
                       accepted_without_verified_reference=sum(k not in verified for k in predicted),
                       coverage=correct / len(verified) if verified else None)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"sha256": hashlib.sha256(raw).hexdigest(),
                   "locale": {"cc": "fr", "l": "english"},
                   "metrics": metrics, "rows": results}, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
