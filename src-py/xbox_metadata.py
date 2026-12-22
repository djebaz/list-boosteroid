"""Conservative Microsoft Store metadata for an unpublished catalogue pilot."""
from collections import Counter
import re
from urllib.parse import urlsplit

from enrich_boosteroid_csv import DescriptionText, description_text
from xbox_price_history import belongs, is_xbox_entry
from xbox_store import compatible_title, game_product, product_titles, title_key

GENRES = {"action": "Action", "adventure": "Adventure", "racing": "Racing",
          "role playing": "RPG", "role-playing": "RPG", "simulation": "Simulation",
          "sports": "Sports", "strategy": "Strategy"}
PEGI_LABELS = {
    "PEGI:MilVio": "Violence", "PEGI:ModVio": "Violence", "PEGI:Vio": "Violence",
    "PEGI:StrVio": "Violence", "PEGI:ExtVio": "Extreme violence", "PEGI:ImpVio": "Violence",
    "PEGI:Fea": "Fear / horror", "PEGI:Hor": "Fear / horror",
    "PEGI:MilSwe": "Language", "PEGI:BadLan": "Language", "PEGI:StrLang": "Language",
    "PEGI:SimGam": "Gambling", "PEGI:Gam": "Gambling", "PEGI:Sex": "Sexual content",
    "PEGI:Drugs": "Drugs", "PEGI:Discr": "Discrimination",
    "PEGI:InGamPur": "In-game purchases", "PEGI:UseInt": "Online interaction",
}
TEXT_FIELDS = {"short_description": "ShortDescription", "long_description": "ProductDescription",
               "developer": "DeveloperName", "publisher": "PublisherName"}
DISPLAY_FIELDS = (*TEXT_FIELDS, "cover_image", "genres", "warnings", "age_rating")
COVER_PREFERENCE = {"TitledHeroArt": 0, "SuperHeroArt": 1}


def select_cover(images):
    eligible = []
    for image in images:
        purpose = image.get("ImagePurpose")
        if purpose not in COVER_PREFERENCE:
            continue
        width, height = image.get("Width"), image.get("Height")
        if type(width) is not int or type(height) is not int or height < 300 or not 1.5 <= width / height <= 2.2:
            continue
        raw = image.get("Uri")
        if not isinstance(raw, str):
            continue
        try:
            url = urlsplit("https:" + raw if raw.startswith("//") else raw)
        except ValueError:
            continue
        # Never pass credentials, tracking queries, private signatures, or arbitrary hosts.
        if (url.scheme == "https" and url.netloc == "store-images.s-microsoft.com"
                and url.path.startswith("/image/") and not url.query and not url.fragment):
            eligible.append((COVER_PREFERENCE[purpose], -width, url.geturl()))
    return min(eligible)[2] if eligible else ""


def plain_text(text):
    parser = DescriptionText()
    parser.feed(text)
    parser.close()
    return "".join(value for _, value in parser.parts)


def normalize(product):
    if not game_product(product):
        return None
    local = next((p for p in product.get("LocalizedProperties") or ()
                  if re.fullmatch(r"en(?:-[a-z]{2})?", (p.get("Language") or "").lower())), None)
    if local is None:
        return None
    fields = {}
    for key, field in TEXT_FIELDS.items():
        value = local.get(field)
        if isinstance(value, str) and value.strip():
            clean = description_text if key == "long_description" else plain_text
            if result := clean(value[:20000]):
                fields[key] = result
    if cover := select_cover(local.get("Images") or ()):
        fields["cover_image"] = cover
    props = product.get("Properties") or {}
    categories = [c.strip() for c in [props.get("Category"), *(props.get("Categories") or ())]
                  if isinstance(c, str) and c.strip()]
    genres = sorted({GENRES[c.casefold()] for c in categories if c.casefold() in GENRES})
    if genres:
        fields["genres"] = genres
    markets = [m for m in product.get("MarketProperties") or () if "FR" in (m.get("Markets") or ())]
    ratings = [r for m in markets for r in m.get("ContentRatings") or () if r.get("RatingSystem") == "PEGI"]
    ages = {m[1] for r in ratings if (m := re.fullmatch(r"PEGI:(3|7|12|16|18)", r.get("RatingId") or ""))}
    if len(ages) == 1:
        fields["age_rating"] = f"PEGI {next(iter(ages))}"
    descriptors = {code for r in ratings for key in ("RatingDescriptors", "InteractiveElements")
                   for code in r.get(key) or () if isinstance(code, str)}
    warnings = sorted({PEGI_LABELS[code] for code in descriptors if code in PEGI_LABELS})
    if warnings:
        fields["warnings"] = warnings
    # Audit these fields without assuming that Store capabilities describe Boosteroid.
    attributes = {a["Name"] for a in props.get("Attributes") or () if isinstance(a.get("Name"), str)
                  and ("Desktop" in (a.get("ApplicablePlatforms") or ())
                       or a["Name"] == "PcGamePad" and not a.get("ApplicablePlatforms"))}
    dates = sorted({m["OriginalReleaseDate"] for m in markets
                    if isinstance(m.get("OriginalReleaseDate"), str)})
    return {"store_id": product["ProductId"], "titles": product_titles(product), "fields": fields,
            "audit": {"unmapped_genres": sorted({c for c in categories if c.casefold() not in GENRES}),
                      "unmapped_warnings": sorted(descriptors - PEGI_LABELS.keys()),
                      "store_release_dates_unverified": dates, "explicit_pc_attributes": sorted(attributes)}}


def select_rows(records, limit):
    steam_groups = {row["game_group_id"] for row in records if row["steam_member"] and row["game_group_id"]}
    candidates = sorted((row for row in records if not row["steam_member"] and is_xbox_entry(row)
                         and row["game_group_id"] not in steam_groups
                         and any(not row[k] for k in ("cover_image", "short_description", "long_description"))),
                        key=lambda row: int(row["boosteroid_id"]))
    count = min(limit, len(candidates))
    if count <= 1:
        return candidates[:count]
    return [candidates[i * (len(candidates) - 1) // (count - 1)] for i in range(count)]


def verified_bindings(rows, price_state):
    return {row["boosteroid_id"]: entry["store_id"] for row in rows
            if (entry := price_state["entries"].get(row["boosteroid_id"]))
            and entry["history"] and entry["title_key"] == title_key(row["title"]) and belongs(entry, row)}


def project(rows, bindings, cache):
    applied, report = {}, []
    counts = Counter()
    baseline, gains = Counter(), Counter()
    for row in rows:
        bid = row["boosteroid_id"]
        sid = bindings.get(bid)
        entry = cache.get(sid) if sid else None
        reason = "no_verified_id" if not sid else "no_cached_english_metadata"
        if entry and entry["store_id"] == sid:
            reason = "identity_unconfirmed"
            if any(compatible_title(row["title"], title, allow_preview=True) for title in entry["titles"]):
                fields = {k: v for k, v in entry["fields"].items() if k in DISPLAY_FIELDS and v}
                applied[bid] = {"store_id": sid, "fields": fields}
                reason = "matched"
        counts[reason] += 1
        present = {("genres" if k == "steam_genres" else "warnings" if k == "content_warnings" else k)
                   for k in (*TEXT_FIELDS, "cover_image", "steam_genres", "content_warnings", "age_rating")
                   if row.get(k) and row[k] != "Unknown"}
        gained = sorted(applied.get(bid, {}).get("fields", {}).keys() - present)
        baseline.update(present)
        gains.update(gained)
        report.append({"boosteroid_id": bid, "title": row["title"], "store_id": sid,
                       "status": reason, "new_fields": gained, "audit": entry.get("audit", {}) if entry else {}})
    return applied, {"sample": len(rows), "statuses": dict(counts), "rows": report,
                     "coverage": {k: {"before": baseline[k], "gained": gains[k],
                                      "still_missing": len(rows) - baseline[k] - gains[k]}
                                  for k in DISPLAY_FIELDS}}
