# Curated CSV export

Run src-py/enrich_boosteroid_csv.py directly. See workflow.md for full commands.
Defaults use data/input/boosteroid-catalogue.csv, data/cache/steam-appdetails/raw/
and data/output/boosteroid-curated.csv. Both curated outputs have 43 fields; the appended game_group_id is shared across matching entries.

-i input, -j raw JSON folder (or parent containing raw/), -o output path,
-a reviewed availability audit CSV, --steam-only single output, --force replace,
--dry-run offline validation without writes or network.

`-S` / `--stable-timestamps` opts into Git-friendly exports. With `--force`,
read the existing full output (or the selected output for `--steam-only`) as
a baseline. Compare all 41 non-timestamp fields by unique Boosteroid ID;
keep the previous `collected_at` for unchanged rows. New or changed rows keep
the normally generated value. Sort by collection and descending numeric ID;
both exports share the same row values. The default mode is unchanged.
UTF-8 BOM, delimiter, existing column order and CSV line endings are unchanged. The appended group field is derived from the full catalogue, including for --steam-only.

-f enables integrated English user tags via fetch_steam_tags.py. --tags-cache
(default data/cache/steam-tags) and --tags-batch (1..100, default 100) control it.
Cached IDs are skipped; batches pause 300 ms. HTTP 429/503 retry after 60 seconds.
Missing/failed tag items are not cached as successful empty results.

-t reads an existing tagged CSV offline; it is mutually exclusive with -f.
Accepted weight columns: steam_tag_weights or the historical steam_tags_votes.
All tag/weight pairs are retained and sorted descending with stable ties. Weights
are the API's scores, not asserted literal vote counts. Noise is not discarded.
Without -f or -t, tags are blank. Outputs may not overwrite any input CSV.

## Fields (43)

boosteroid_id, boosteroid_collection, title, steam_appid, store_url,
developer, publisher, short_description, long_description,
boosteroid_genres, boosteroid_genre_ids, steam_genres, steam_genre_ids,
steam_categories, steam_category_ids, steam_tags, steam_tag_weights,
content_type, single_player, multiplayer, coop, pvp, local_multiplayer,
online_multiplayer, split_screen, controller_support,
age_rating, content_warnings, is_free, availability,
price_original, price_current, currency, discount_percent,
release_date, coming_soon, metacritic_score, recommendations_count,
dlc_count, cover_image, api_status, collected_at.

## Rules

- English headers only. Steam selection is a case-insensitive substring match.
- Preserve source order by default and original game titles; non-Steam source data is retained.
- English Steam descriptions/categories/genres require English JSON; no translation.
- Long descriptions use cached `about_the_game`, falling back to `detailed_description`. Preserve readable paragraph/line breaks, list markers and controlled heading/emphasis runs in the existing field; source attributes and unsupported markup are stripped. See the [description format and rebuild contract](../boosteroid-viewer-build.md#readable-long-descriptions-pr-11). Short descriptions remain compact.
- Prices use France context and numeric major units; unknown values remain blank.
- Compact | lists preserve aligned labels/IDs and tag weights.
- Join by App ID, never guessed title similarity.
- A Steam storefront link can be the parent game's landing page for a demo,
  trial, beta or playtest. Explicit demo titles, names ending in “Free Trial”
  or a source-free “Trial,” and explicit beta/playtest suffixes require
  compatible Steam metadata before enrichment. Steam can classify a correctly
  named beta as a demo. On a type mismatch, keep the source title, flags and
  landing link, record `variant_appid`, and leave parent offer and metadata
  fields blank. Variant rows without a verified Steam response also skip
  Steam tags. Cache response IDs are independently checked for redirects.
  For explicitly named betas and playtests, the collector checks Steam's public
  Store Browse playtest relationships and requires one exact, case-insensitive
  title match. It fetches that app's own appdetails and records the relationship
  in the full run's input manifest, keyed to the source CSV checksum.
  The curator uses the matched app's own metadata while preserving the source
  free flag and beta type. Unavailable or ambiguous matches retain the guarded
  fallback. When a verified playtest lacks cover art or a description, the
  curator can fill that field from the verified parent game's cached Steam
  response for display in the viewer. Fallback descriptions begin with a
  base-game label, and the details panel identifies a fallback cover. The
  playtest's own content always takes precedence. Other missing display
  fields are listed under Base game metadata in the detail view when the
  parent supplies them. The labelled context does not replace the
  playtest's own price, availability, ratings, tags, or capability fields
  used for filters and sorting.
- api_status distinguishes ok, not_steam, missing_appid, api_success_false,
  variant_appid, appid_redirect and other cache/error conditions.
- availability is true or a short reason, not a universal checkout guarantee.
  API heuristics include coming_soon, check_package, requires_base, no_offer,
  unknown_<status>. Reviewed audit classifications override matching IDs.
- Empty prices are not conclusive evidence of delisting. Reviewed audit evidence
  is dated; refresh it explicitly rather than presenting it as current availability.

- `game_group_id`: shared deterministic identifier for matching game/edition entries; blank for singletons or ambiguous Steam App IDs. No manual match decisions are used.
