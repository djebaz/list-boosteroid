"""Research-only Steam AppID discovery and replay; never modifies production data."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src-py"))
from audit_cross_store_matches import companies, steam_appids
from fetch_steam_appdetails import pace_request_starts
from game_identity import SUFFIX, first_word, identity_decision, normalized, title_tokens
from steam_playtests import PLAYTEST_SUFFIX, related_appid

STORE = "https://store.steampowered.com"
STRATEGIES = ("strict", "relaxed", "identity_first")
# A product-kind guard, not an edition normalizer. The shared identity rules own editions.
NON_GAME_LABEL = re.compile(r"\b(?:demo|playtest|beta|alpha|trial|dlc|soundtrack)\s*$")
EVENT = re.compile(r"(?:steam )?next fest .*20\d\d(?: edition)?")


def variant(title):
    return bool(PLAYTEST_SUFFIX.search(SUFFIX.sub("", title)) or NON_GAME_LABEL.search(normalized(title)))


def projected_details(payload, appid):
    entry = payload.get(str(appid)) if isinstance(payload, dict) else None
    if not isinstance(entry, dict):
        return {"status": "missing_response"}
    if entry.get("success") is not True:
        return {"status": "steam_unsuccessful"}
    data = entry.get("data")
    if not isinstance(data, dict):
        return {"status": "invalid_payload"}
    return {
        "status": "ok",
        "appid": related_appid(data.get("steam_appid")),
        "title": data.get("name") if isinstance(data.get("name"), str) else "",
        "type": data.get("type") if isinstance(data.get("type"), str) else "",
        **{field: [v for v in data[field] if isinstance(v, str)]
           if isinstance(data.get(field), list) else [] for field in ("developers", "publishers")},
    }


def company_evidence(target, detail):
    result = {}
    for field in ("developer", "publisher"):
        # Exporter lists use commas; the historical audit helper expects pipes.
        left = companies(target.get(field, "").replace(",", "|"))
        right = companies("|".join(detail.get(field + "s", ())))
        result[field] = {
            "source": sorted(left), "steam": sorted(right), "common": sorted(left & right),
            "conflict": bool(left and right and left != right),
        }
    return result


def compare(target, appid, discovery_title, detail):
    left = target["title"]
    right = detail.get("title") or discovery_title
    identity, conflicts = identity_decision(left, right)
    reasons = list(conflicts)
    if variant(left) or variant(right):
        reasons.append("variant_requires_separate_review")
    elif detail.get("status") == "ok" and (detail.get("appid") != appid or detail.get("type") != "game"):
        reasons.append("product_type_or_appid_mismatch")
    if identity == "manual_review":
        reasons.append("nonmatching_title_identity")
    if detail.get("status") != "ok":
        reasons.append("not_validated:" + detail.get("status", "not_requested"))
    evidence = company_evidence(target, detail)
    if not any(v["common"] for v in evidence.values()):
        reasons.append("no_company_corroboration")
    reasons.extend("conflicting_" + f for f, v in evidence.items() if v["conflict"])
    return {"appid": appid, "discovery_title": discovery_title, "details": detail,
            "normalized_target": normalized(left), "normalized_candidate": normalized(right),
            "identity": identity, "companies": evidence, "reasons": reasons}


def decide(target, candidates, strategy, incomplete=False):
    if EVENT.fullmatch(normalized(target["title"])):
        return {"status": "not_applicable", "reason": "festival_not_game"}
    if variant(target["title"]):
        return {"status": "manual_review", "reason": "variant_requires_separate_review"}
    exact = [c for c in candidates if c["identity"] == "same_game"]
    # A same-title candidate that lacks validation must block acceptance, even
    # if another candidate would pass the chosen company policy.
    viable = [c for c in exact if "product_type_or_appid_mismatch" not in c["reasons"]]
    if incomplete or len(viable) > 1:
        return {"status": "manual_review", "reason": "incomplete_or_competing_candidates"}
    if viable:
        c = viable[0]
        if c["details"].get("status") != "ok" or "variant_requires_separate_review" in c["reasons"]:
            return {"status": "manual_review", "reason": "missing_or_variant_validation"}
        if strategy != "identity_first" and "no_company_corroboration" in c["reasons"]:
            return {"status": "manual_review", "reason": "no_company_corroboration"}
        if strategy == "strict" and any(v["conflict"] for v in c["companies"].values()):
            return {"status": "manual_review", "reason": "company_conflict"}
        return {"status": "automatic", "appid": c["appid"], "reason": "unique_validated_identity"}
    if any(c["identity"] == "manual_review" for c in candidates):
        return {"status": "manual_review", "reason": "title_variant_or_near_match"}
    if candidates:
        return {"status": "rejected", "reason": "product_or_identity_conflict"}
    return {"status": "unresolved", "reason": "no_comparable_app"}


def trusted_resolution(row, reviewed=None):
    """Keep upstream references and explicitly reviewed mappings distinguishable."""
    appids = steam_appids(row)
    if EVENT.fullmatch(normalized(row["title"])):
        return {"status": "not_applicable", "reason": "festival_not_game"}
    if variant(row["title"]) or len(appids) > 1:
        return {"status": "manual_review", "reason": "variant_or_competing_source_urls",
                "source_appids": sorted(appids)}
    if appids:
        return {"status": "known", "appid": next(iter(appids)), "tier": "upstream_url",
                "reason": "source_reference_not_revalidated"}
    if reviewed is None or reviewed["match_status"] != "verified":
        return None
    appid = reviewed["steam_app_id"]
    if (reviewed["boosteroid_id"] != row["id"] or reviewed["boosteroid_title"] != row["title"]
            or steam_appids({"store_urls": reviewed["steam_url"]}) != {appid}
            or not reviewed["evidence_urls"].strip()):
        return {"status": "manual_review", "reason": "stale_or_invalid_reviewed_mapping"}
    return {"status": "known", "appid": appid, "tier": "reviewed_mapping",
            "reason": "explicit_review", "evidence_urls": reviewed["evidence_urls"]}


def local_decision(target, candidates, strategy):
    if not candidates:
        return None
    if len({c["appid"] for c in candidates}) > 1:
        return {"status": "manual_review", "reason": "competing_local_appids",
                "tier": "local_catalogue_cache"}
    result = decide(target, candidates, strategy)
    if result["status"] in ("automatic", "manual_review"):
        return dict(result, tier="local_catalogue_cache")
    return None


class Steam:
    def __init__(self, rate, budget):
        self.interval = 60 / rate
        self.budget = budget
        self.last = None
        self.calls = Counter()
        self.errors = Counter()
        self.details = {}
        self.searches = {}
        self.stop = False

    def request(self, endpoint, **params):
        if self.stop or sum(self.calls.values()) >= self.budget:
            return None, "budget_or_cooldown_stop"
        self.last = pace_request_starts(self.interval, self.last)
        self.calls[endpoint] += 1
        query = urlencode(dict(params, cc="fr", l="english"))
        try:
            with urlopen(f"{STORE}/api/{endpoint}/?{query}", timeout=15) as response:
                return json.load(response), "ok"
        except (OSError, ValueError) as exc:
            status = getattr(exc, "code", type(exc).__name__)
            self.errors[f"{endpoint}:{status}"] += 1
            if status == 429:
                self.stop = True  # Preserve partial evidence; no blind retries.
            return None, f"request_failed:{status}"

    def search(self, term):
        if term not in self.searches:
            raw, status = self.request("storesearch", term=term)
            items = raw.get("items") if isinstance(raw, dict) else None
            if items is None and isinstance(raw, dict) and raw.get("total") == 0:
                items = []
            if not isinstance(items, list):
                status = "invalid_payload" if status == "ok" else status
                items = []
            self.searches[term] = {
                "status": status, "returned": len(items),
                "reported_total": raw.get("total") if isinstance(raw, dict) else None,
                "items": [{"appid": related_appid(item.get("id")), "title": item["name"]}
                          for item in items if isinstance(item, dict) and item.get("type") == "app"
                          and related_appid(item.get("id")) and isinstance(item.get("name"), str)],
            }
        return self.searches[term]

    def detail(self, appid):
        if appid not in self.details:
            raw, status = self.request("appdetails", appids=appid)
            self.details[appid] = (projected_details(raw, appid) if status == "ok"
                                   else {"status": status})
        return self.details[appid]


def candidate_inputs(row, terms, searches):
    # Shared discovery's exact-key and first-word buckets; similarity ranking does
    # not participate in acceptance. Retain all exact candidates in the response.
    title = row["title"]
    result = {}
    for term in terms:
        for item in searches[term]["items"]:
            name = item["title"]
            if normalized(name) == normalized(title) or (first_word(name) and first_word(name) == first_word(title)):
                result.setdefault(item["appid"], []).append(name)
    return sorted(((key, min(names, key=lambda n: (normalized(n) != normalized(title), n)))
                   for key, names in result.items()), key=lambda pair: int(pair[0]))


def discovery(row, api):
    title = SUFFIX.sub("", row["title"]).strip()
    if EVENT.fullmatch(normalized(title)) or variant(title):
        return []
    terms = []
    for term in dict.fromkeys((title, " ".join(title_tokens(title)))):
        if not term:
            continue
        terms.append(term)
        reply = api.search(term)
        if any(normalized(item["title"]) == normalized(title) for item in reply["items"]):
            break
    for appid, name in candidate_inputs(row, terms, api.searches):
        if normalized(name) == normalized(title):
            api.detail(appid)
    return terms


def api_evidence(target, terms, searches, details):
    candidates = [compare(target, appid, name, details.get(appid, {"status": "not_requested"}))
                  for appid, name in candidate_inputs(target, terms, searches)]
    return candidates, any(searches[term]["status"] != "ok" for term in terms)


def write_new(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
        out.write("\n")


def capture(args):
    targets = json.loads(args.targets.read_text(encoding="utf-8"))
    fields = {"id", "title", "developer", "publisher"}
    if any(set(row) != fields for row in targets):
        raise ValueError("Cold capture accepts only masked target fields, never references or URLs")
    if args.output.exists() or not 0 < args.rate <= 90 or args.budget < 1:
        raise ValueError("Need a new output file, positive budget and rate in (0,90]")
    api = Steam(args.rate, args.budget)
    started = time.monotonic()
    terms = {}
    for index, row in enumerate(targets, 1):
        terms[row["id"]] = discovery(row, api)
        if index % 25 == 0:
            print(index, dict(api.calls), dict(api.errors), flush=True)
    metrics = {"seconds": round(time.monotonic() - started, 3), "calls": dict(api.calls),
               "errors": dict(api.errors), "rate": args.rate, "budget": args.budget,
               "locale": {"cc": "fr", "l": "english"}}
    write_new(args.output, {"metrics": metrics, "targets": targets, "terms": terms,
                            "search": api.searches, "details": api.details})
    print(json.dumps(metrics), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("targets", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rate", type=float, default=30)
    parser.add_argument("--budget", type=int, default=650)
    capture(parser.parse_args())


if __name__ == "__main__":
    main()
