# Pipeline architecture

src-js/export_boosteroid_catalogue.js -> data/input/boosteroid-catalogue.csv
 -> src-py/fetch_steam_appdetails.py -> data/cache/steam-appdetails/raw/
 -> src-py/enrich_boosteroid_csv.py -> data/output/ (two curated CSVs)
 -> src-py/generate_catalogue_html.py -> data/output/boosteroid-catalogue.html + boosteroid-catalogue.json

The curator optionally calls src-py/fetch_steam_tags.py and caches results in
 data/cache/steam-tags/. The tags module is imported, not a separate CLI.
The optional page auditor saves evidence in data/audits/steam-availability/.
The reviewed audit CSV is a separate input, not automatically generated evidence.

## Contracts

- Source CSV: id,title,is_free,price_status,collection,developer,publisher,genres,
  genre_ids,unavailable,store_urls,maintenance,controller_support,platforms,price_type,url.
- UTF-8 BOM; semicolon-delimited CSV; quoted cells; compact | multi-value lists.
- Steam detection: platforms contains steam, case-insensitive.
- Join by Steam App ID from store URLs; never infer IDs from title similarity.
- English descriptions, localized genres/categories and community tags; cc=fr prices.
- Preserve original game titles, names, URLs and numeric IDs.
- Genre/category pairs and tag/weight pairs remain aligned; classification is important.
- Curated output has 43 fields; game_group_id is derived from shared generic identity rules. All-platform export preserves source order and rows;
  Steam-only export retains Steam rows even when metadata or IDs are missing.
- Demo variants and redirect mismatches must not silently receive a parent game's data.
- Availability is a reason-coded heuristic or reviewed evidence, not guaranteed checkout.
- English cache locale marker is mandatory for collector cache reuse.

The HTML generator reads both curated CSVs, validates the Steam subset by ID,
and embeds one compact dataset with the template, CSS and JavaScript. No network
requests are required. The enrichment workflow generates and verifies HTML before
publishing all outputs; the separate HTML workflow can rebuild without enrichment.

No runtime Python dependencies. No Node execution: the exporter JS runs in the authenticated
browser tab and never saves credentials. No launcher wrappers or application package are needed. Generated HTML and ZIPs
are distributed through catalogue-data and Actions artifacts; ZIPs are never
committed. Release automation remains out of scope.
