"""Normalize metadata for verified Microsoft Store PC products."""
from collections import Counter
import re
from urllib.parse import urlsplit

from catalogue_model import SHARED_FIELDS, missing, resolve_games
from enrich_boosteroid_csv import DescriptionText, description_text
from steam_identity import load_registry, recovered_offer
from xbox_price_history import belongs, is_xbox_entry
from xbox_store import compatible_title, game_product, product_titles, title_key

GENRES = {"action": "Action", "adventure": "Adventure", "racing": "Racing",
          "role playing": "RPG", "role-playing": "RPG", "simulation": "Simulation",
          "sports": "Sports", "strategy": "Strategy"}
PEGI_LABELS = {
    "PEGI:MilVio": "Violence", "PEGI:ModVio": "Violence", "PEGI:Vio": "Violence",
    "PEGI:StrVio": "Extreme violence", "PEGI:ExtVio": "Extreme violence", "PEGI:ImpVio": "Violence",
    "PEGI:Fea": "Fear / horror", "PEGI:Hor": "Fear / horror",
    "PEGI:MilSwe": "Language", "PEGI:BadLan": "Language", "PEGI:StrLang": "Language",
    "PEGI:SimGam": "Gambling", "PEGI:Gam": "Gambling", "PEGI:Sex": "Sexual content",
    "PEGI:Drugs": "Drugs", "PEGI:Discr": "Discrimination",
    "PEGI:InGamPur": "In-game purchases", "PEGI:UseInt": "Online interaction",
}
TEXT_FIELDS = {"short_description": "ShortDescription", "long_description": "ProductDescription",
               "developer": "DeveloperName", "publisher": "PublisherName"}
DISPLAY_FIELDS = (*TEXT_FIELDS, "cover_image", "genres", "warnings", "age_rating")
COVERAGE_FIELDS = {**{k: k for k in TEXT_FIELDS}, "cover_image": "cover_image",
                   "genres": "steam_genres", "warnings": "content_warnings", "age_rating": "age_rating"}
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
                       "pegi_descriptor_codes": sorted(descriptors),
                      "unmapped_warnings": sorted(descriptors - PEGI_LABELS.keys()),
                      "store_release_dates_unverified": dates, "explicit_pc_attributes": sorted(attributes)}}


def select_rows(records, limit, *, matched=False):
    steam_groups = {row["game_group_id"] for row in records if row["steam_member"] and row["game_group_id"]}
    candidates = sorted((row for row in records if not row["steam_member"] and is_xbox_entry(row)
                          and (row["game_group_id"] in steam_groups) == matched
                          and (matched or any(missing(row.get(k) or "")
                                              for k in COVERAGE_FIELDS.values()))),
                        key=lambda row: int(row["boosteroid_id"]))
    count = min(limit, len(candidates))
    if count <= 1:
        return candidates[:count]
    return [candidates[i * (len(candidates) - 1) // (count - 1)] for i in range(count)]


def verified_bindings(rows, price_state):
    return {row["boosteroid_id"]: entry["store_id"] for row in rows
            if (entry := price_state["entries"].get(row["boosteroid_id"]))
            and entry["history"] and entry["title_key"] == title_key(row["title"]) and belongs(entry, row)}


def project(rows, bindings, cache, *, steam_rows=()):
    applied, report = {}, []
    counts = Counter()
    baseline, gains = Counter(), Counter()
    sources_by_index = {}
    if steam_rows:
        registry = load_registry()
        records = [dict(row, recovered_appid=recovered_offer(row, registry) or "") for row in (*rows, *steam_rows)]
        games, _ = resolve_games(records)
        for members, _, sources in games:
            for index in members:
                sources_by_index[index] = {field: records[source][field]
                                           for field, source in zip(SHARED_FIELDS, sources) if source >= 0}
    for index, row in enumerate(rows):
        bid = row["boosteroid_id"]
        sid = bindings.get(bid)
        entry = cache.get(sid) if sid else None
        reason = "no_verified_id" if not sid else "no_cached_english_metadata"
        if entry and entry["store_id"] == sid:
            reason = "identity_unconfirmed"
            if any(compatible_title(row["title"], title, allow_preview=True) for title in entry["titles"]):
                fields = {k: v for k, v in entry["fields"].items() if k in DISPLAY_FIELDS and v}
                if fields:
                    applied[bid] = {"store_id": sid, "fields": fields}
                    reason = "matched"
                else:
                    reason = "no_display_metadata"
        counts[reason] += 1
        present = {field for field, key in COVERAGE_FIELDS.items()
                   if not missing(row.get(key) or sources_by_index.get(index, {}).get(key, ""))
                   or key in sources_by_index.get(index, {})}
        gained = sorted(applied.get(bid, {}).get("fields", {}).keys() - present)
        baseline.update(present)
        gains.update(gained)
        report.append({"boosteroid_id": bid, "title": row["title"], "store_id": sid,
                       "status": reason, "new_fields": gained, "audit": entry.get("audit", {}) if entry else {}})
    return applied, {"sample": len(rows), "statuses": dict(counts), "rows": report,
                     "coverage": {k: {"before": baseline[k], "gained": gains[k],
                                      "still_missing": len(rows) - baseline[k] - gains[k]}
                                  for k in DISPLAY_FIELDS}}


def validate_fields(fields):
    """Allow only the normalized fields shared by the cache and catalogue."""
    if not isinstance(fields, dict) or not fields or set(fields) - set(DISPLAY_FIELDS):
        raise ValueError("Invalid Xbox metadata fields")
    for key, value in fields.items():
        if key == "genres" or key == "warnings":
            allowed = (GENRES if key == "genres" else PEGI_LABELS).values()
            if (not isinstance(value, list) or not value
                    or any(not isinstance(item, str) or item not in allowed for item in value)
                    or len(value) != len(set(value))):
                raise ValueError("Invalid normalized Xbox labels")
        elif not isinstance(value, str) or not value.strip() or len(value) > 40000:
            raise ValueError("Invalid Xbox metadata text")
        elif key == "cover_image" and value != select_cover(
                [{"ImagePurpose": "TitledHeroArt", "Width": 1920, "Height": 1080, "Uri": value}]):
            raise ValueError("Invalid Xbox cover URL")
        elif key == "age_rating" and not re.fullmatch(r"PEGI (3|7|12|16|18)", value):
            raise ValueError("Invalid Xbox age rating")


def validate_catalogue_metadata(overlay, xbox_history):
    """A public overlay must refer to the same verified paid PC offer as history."""
    if not isinstance(overlay, dict):
        raise ValueError("Invalid Xbox metadata overlay")
    for bid, row in overlay.items():
        if (not isinstance(row, dict) or set(row) != {"store_id", "fields"}
                or not xbox_history.get(bid, {}).get("history")
                or xbox_history[bid]["store_id"] != row["store_id"]):
            raise ValueError("Xbox metadata is not bound to a verified catalogue offer")
        validate_fields(row["fields"])
