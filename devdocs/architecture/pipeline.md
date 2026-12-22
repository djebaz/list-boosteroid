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
  genre_ids,unavailable,store_urls,maintenance,controller_support,platforms,price_type,url,launch_platforms (legacy exports omit the last field).
- UTF-8 BOM; semicolon-delimited CSV; quoted cells; compact | multi-value lists.
- Steam detection: explicit launch_platforms contains steam, case-insensitive; fall back to legacy platforms when absent or blank. Original store keys and URLs stay aligned in the raw export.
- Join by Steam App ID from a unique upstream Steam app URL or, for a missing store URL, from the reviewed seed registry plus persisted recovery state. Collection, curation, the Steam subset and price refresh share that resolution. Explicit Steam-labelled rows with a blank platform can enter the Steam subset when recovered; launch platform names are collected independently in #42. Curation preserves the empty upstream URL and validates recovered metadata against the recorded Steam title and Game type. The v3 viewer labels recovered links separately, and validated recovered entries can contribute fields within their existing groups under the same metadata and artwork safeguards as upstream entries.
- Incremental and price-refresh builds run identity-first discovery before collection, with at most eight candidates and 12 requests per run at the existing request pace. The cursor rotates through unresolved entries; conflicts and missing evidence never become mappings. Successful production builds persist recovery under `data/output/steam-appid-recovery.json`, separate from the Steam metadata cache; PR runs use isolated state and never write production mappings. HTML-only builds do not discover. The tracked seed registry takes precedence over automatic state, and an upstream link wins over both.
- English descriptions, localized genres/categories and community tags; cc=fr prices. Long descriptions retain paragraph and line breaks and unordered/ordered list markers; recognized heading and emphasis runs use the versioned string format documented in the viewer build notes. Unformatted descriptions remain plain text and short descriptions remain compact. Quoted CSV and JSON retain newlines.
- Preserve original game titles, names, URLs and numeric IDs.
- Genre/category pairs and tag/weight pairs remain aligned; classification is important.
- Curated output has 44 fields (append launch_platforms; 42/43-field snapshots remain readable); game_group_id is derived from shared generic identity rules. All-platform export preserves source order and rows;
  Steam-only export retains Steam rows even when metadata or IDs are missing.
- Demo variants and redirect mismatches must not silently receive a parent game's data.
- Availability is a reason-coded heuristic or reviewed evidence, not guaranteed checkout.
- English cache locale marker is mandatory for collector cache reuse.

The HTML generator reads both curated CSVs, validates the Steam subset by ID,
and embeds one compact dataset with the template, CSS and JavaScript. No network
requests are required. The enrichment workflow generates and verifies HTML before
persisting all production outputs; manual html_only mode rebuilds without enrichment.

No runtime Python dependencies. No Node execution: the exporter JS runs in the authenticated
browser tab and never saves credentials. No launcher wrappers or application package are needed. Generated HTML and ZIPs
are distributed through private main production outputs and private Actions artifacts; ZIPs are never
committed. PR artifacts, private previews and legacy test snapshots are excluded from production. Release automation remains out of scope.

## Game-first catalogue model (approved direction, issue #8)

The owner reviewed the full catalogue during PR #9, iteratively refined the shared grouping rules, and reported no remaining grouping errors in that reviewed snapshot. The existing `game_group_id` is authoritative for viewer game identity; an empty key denotes a distinct singleton. This is snapshot review evidence, not a guarantee about all future inputs.

- Preserve the existing generic grouping rules and their edition, numeric and conflicting Steam App ID safeguards. Do not create a second sharing identity test, company-equality gate, raw-source identity recheck, manual per-pair approval requirement or separate verified-membership list for established groups. Candidate discovery outside these groups remains diagnostic.
- Python resolves membership and metadata sources once at HTML build time. JSON v3 uses compact positional entry and game records with direct indices; each original storefront entry is preserved. The envelope contains `version`, `preview`, `fields`, `entries`, `shared_fields` and `games`. A game is `[members, representative, sources]`: member indices are ordered Steam-first then descending Boosteroid ID, representative is the first index, and sources is either empty or a vector aligned with `shared_fields` (-1 for no source). The original group key remains in entries for backward tooling and publication validation. A field source must be a successful cached Steam base-game row with its own canonical App ID link; no new target identity check is applied. Existing entry values win, with shared metadata filling only unknown/missing fields. Store shared metadata once and reference the source, with deterministic source selection and field-level provenance. Use existing populated Steam metadata for compatible shared fields, including descriptions, developer/publisher, warnings, Steam genres/tags/categories, Metacritic, recommendations, release date/status, content type, DLC count, age rating and the eight capability fields. The existing shared metadata note records their Steam provenance; storefront selection never limits the donor pool. Do not overwrite or discard conflicting original values. Validate Steam cover URLs (including numbered alternate header assets) against the source App ID and existing approved artwork scope; no new native Boosteroid artwork or provider collection is authorized. Identity is not a determination of legal reuse rights.
- Keep prices, currency, discounts, free-game status, offer availability, store URLs, Steam membership and price history storefront-specific. Preserve original nonmissing metadata, including explicit false and zero; inherited capabilities and age ratings describe the Steam source, not independent Xbox verification. Attribute Steam taxonomies, Metacritic and recommendations explicitly to Steam; shared descriptions/warnings/artwork retain source provenance. Missing values remain unknown when no suitable source exists.
- JavaScript consumes precomputed relationships, indexes shared metadata once where practical and counts games directly. A game matches only when one member satisfies all applicable storefront constraints together with shared game metadata; never combine prices or offer status from different offers; shared capability metadata may fill missing values on the matching entry. Preserve all five display modes, existing navigation, representative selection and sorting semantics. The [Prices view](../boosteroid-viewer-build.md#prices-view-and-history) and the detail chart compare embedded Steam and Xbox PC observations (France, EUR) across the same game group, regardless of the storefront filter. The primary price, discount and price sort/filter still use the matching offers. Values carried between shared catalogue dates are derived only for rendering and never become observations, update sort timestamps or change collection and storage.
- Leave collectors, both curated CSV schemas, cache, collection budgets and publication contracts unchanged. JSON v3 is a viewer-only contract change; preserve v2 read compatibility where required and update publication validation alongside the encoder and decoder. Measure actual build coverage, rejected or unusable fields, v2/v3 byte sizes and generation time. Browser speed gains require browser measurements. Validate through existing GitHub Actions, without local test runs or network collection solely for validation.

This section supersedes the earlier production identity/reuse direction that required additional corroboration for already-established groups. Historical private audit tools and records remain unchanged and do not become production inputs. Runtime implementation uses JSON v3; validation status is recorded separately in the pull request.
