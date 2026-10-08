#!/usr/bin/env python3
"""Add Steam user tags (names + vote weights) to a CSV, using Steam's own store API
(IStoreBrowseService/GetItems), which accepts many app ids per request.
No API key needed. About 1,500 games take well under a minute.

Usage:
    python3 add_steam_tags.py boosteroid-catalogue-2026-10-08_3.csv
    python3 add_steam_tags.py file.csv --top 30        (keep the 30 most voted tags, default 20)
    python3 add_steam_tags.py file.csv --batch 50      (app ids per request, default 100)

Input: a ";"-delimited CSV with either a steam_appid column or a Steam store link
(/app/<id>) in the store_urls, store_url or url column.

Output: <name>_tags.csv with three extra columns:
    steam_appid        Steam app id
    steam_tags         "Racing | Driving | Open World ..."   (English names, most voted first)
    steam_tags_votes   "1130 | 899 | 824 ..."                (same order)

Games that are not on Steam (Xbox, Epic, ...) get no tags.
Answers are cached in tags_cache.jsonl; run the script again and it only fetches what is missing.
Standard library only, nothing to install.
"""
import csv, json, os, re, sys, time, urllib.parse, urllib.request, urllib.error

DELIM = ";"
PAUSE = 1.5  # seconds between requests (be gentle with the store API)
ITEMS_URL = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
TAGS_URL = "https://api.steampowered.com/IStoreService/GetTagList/v1/"
CACHE = "tags_cache.jsonl"
TAGLIST_CACHE = "tag_names.json"


def http_json(url, params, retries=4):
    """GET a JSON answer, retrying on errors. Returns None after repeated failures."""
    full = url + "?" + urllib.parse.urlencode(params)
    for attempt in range(retries):
        try:
            req = urllib.request.Request(full, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            wait = 120 if e.code in (429, 503) else 5  # rate limited: wait 2 minutes
            if e.code in (400, 413, 414):  # request too big: the caller will split it
                return None
        except Exception:
            wait = 5
        time.sleep(wait * (attempt + 1))
    return None


def load_tag_names():
    """Return {tagid: English name}, downloaded once and cached."""
    if os.path.exists(TAGLIST_CACHE):
        return {int(k): v for k, v in json.load(open(TAGLIST_CACHE, encoding="utf-8")).items()}
    data = http_json(TAGS_URL, {"language": "english"})
    if not data:
        sys.exit("Could not download the tag list from Steam. Check your connection and retry.")
    names = {t["tagid"]: t["name"] for t in data["response"]["tags"]}
    json.dump(names, open(TAGLIST_CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    return names


def fetch_batch(appids, top_n):
    """Fetch tags for a list of app ids. Returns {appid: [[tagid, weight], ...]}.
    If the request fails, it is split in two halves and retried."""
    payload = {
        "ids": [{"appid": int(a)} for a in appids],
        "context": {"language": "english", "country_code": "US"},
        "data_request": {"include_tag_count": top_n},
    }
    data = http_json(ITEMS_URL, {"input_json": json.dumps(payload)})
    if data is None:
        if len(appids) == 1:
            print(f"  ! app {appids[0]}: request failed, skipped (run again to retry)")
            return {}
        mid = len(appids) // 2
        time.sleep(PAUSE)
        out = fetch_batch(appids[:mid], top_n)
        time.sleep(PAUSE)
        out.update(fetch_batch(appids[mid:], top_n))
        return out
    result = {}
    for item in data.get("response", {}).get("store_items", []):
        a = str(item.get("appid") or item.get("id") or "")
        if a:
            tags = item.get("tags") or []
            result[a] = [[t["tagid"], t.get("weight", 0)] for t in tags][:top_n]
    # app ids that Steam did not return at all (removed, region locked...): mark as empty
    for a in appids:
        result.setdefault(str(a), [])
    return result


def appid_of(row):
    """Return steam_appid if the column exists, else extract it from a Steam store link."""
    a = (row.get("steam_appid") or "").strip()
    if a:
        return a
    for col in ("store_urls", "store_url", "url"):
        m = re.search(r"store\.steampowered\.com/app/(\d+)", row.get(col) or "")
        if m:
            return m.group(1)
    return ""


def load_cache():
    cache = {}
    if os.path.exists(CACHE):
        for line in open(CACHE, encoding="utf-8"):
            line = line.strip()
            if line:
                d = json.loads(line)
                cache[d["appid"]] = d["tags"]
    return cache


def main(path, top_n, batch):
    raw = open(path, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines(True), delimiter=DELIM))
    for r in rows:
        r["steam_appid"] = appid_of(r)
    fields = list(rows[0].keys())
    if "steam_appid" not in fields:
        fields.insert(0, "steam_appid")
    fields += ["steam_tags", "steam_tags_votes"]

    names = load_tag_names()
    appids = list(dict.fromkeys(r["steam_appid"] for r in rows if r["steam_appid"]))
    cache = load_cache()
    todo = [a for a in appids if a not in cache]
    print(f"{len(rows)} games, {len(appids)} unique Steam app ids, "
          f"{len(cache)} already cached, {len(todo)} to fetch in "
          f"{-(-len(todo) // batch)} requests")

    with open(CACHE, "a", encoding="utf-8") as cf:
        for i in range(0, len(todo), batch):
            chunk = todo[i:i + batch]
            got = fetch_batch(chunk, top_n)
            for a, tags in got.items():
                cache[a] = tags
                cf.write(json.dumps({"appid": a, "tags": tags}) + "\n")
            cf.flush()
            print(f"  {min(i + batch, len(todo))}/{len(todo)} fetched")
            time.sleep(PAUSE)

    out = os.path.splitext(path)[0] + "_tags.csv"
    with open(out, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, delimiter=DELIM, lineterminator="\r\n")
        w.writeheader()
        for r in rows:
            t = cache.get(r["steam_appid"], [])
            r["steam_tags"] = " | ".join(names.get(tid, f"tag{tid}") for tid, _ in t)
            r["steam_tags_votes"] = " | ".join(str(wt) for _, wt in t)
            w.writerow(r)
    with_tags = sum(1 for r in rows if r["steam_tags"])
    print(f"Written: {out} ({with_tags} of {len(rows)} games have tags)")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    top, batch = 20, 100
    for flag in ("--top", "--batch"):
        if flag in args:
            i = args.index(flag)
            val = int(args[i + 1])
            del args[i:i + 2]
            if flag == "--top":
                top = val
            else:
                batch = val
    main(args[0], top, batch)
