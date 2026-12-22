# Catalogue HTML generation

The authoritative data is the two curated CSVs (43 columns each; legacy 42-column snapshots remain readable).
The generator reads the complete full catalogue and validates Steam subset rows by
Boosteroid ID and exact CSV values. It embeds each game once. The version-2 JSON
payload contains one shared field array, positional records and a preview flag.
The viewer retains all user-visible fields plus Boosteroid identity and Steam
membership and game_group_id; the seven unused technical fields remain in the CSVs. Descriptions
and source strings are preserved. No network calls, cover downloads, external
runtime scripts or third-party Python packages are needed.

Run from the repository root (PowerShell, Python 3.11+):

```powershell
python .\src-py\generate_catalogue_html.py
python .\src-py\generate_catalogue_html.py --check
python .\src-py\generate_catalogue_html.py --preview
python .\src-py\generate_catalogue_html.py --preview --check
```

By default read both CSVs from `data/output/` and write
`data/output/boosteroid-catalogue.html` and its byte-identical embedded payload as `data/output/boosteroid-catalogue.json`. Use `--input-dir` to select another
CSV directory, `--output` to select a destination, and `--metrics` to write
a separate JSON file reporting size, row counts, hash and generation duration.
Only explicit `--preview` uses the ten-record fixture; it writes the ignored
`data/output/boosteroid-viewer-preview.html` by default. Do not publish fixture
output or manually edit any generated HTML. The temporary committed prototype
has been removed from the implementation branch. The historical prototype is
preserved on `preview/issue-4-catalogue-viewer`. Offline tests build fixtures
directly without relying on a committed HTML artifact.

The **Build Boosteroid catalogue** workflow offers manual html_only mode,
which uses existing compatible curated CSVs and applicable price state without
contacting Steam. It verifies deterministic HTML/JSON, grouped viewer behavior
and publication safety. Relevant automatic changes use the same incremental
collection/curation/render pipeline. Production outputs are tracked on main;
PR caches stay in isolated one-day artifacts. On same-repository PRs, the existing
Preview build job updates one **Catalogue preview** comment after uploading the
validated HTML. Its artifact expires after seven days. No separate job writes
archives or commit statuses, and the preview never updates a branch or enters
production.

GitHub Actions commits do not recursively start push workflows. Failed generation
or exhausted budgets preserve the previous valid output set.

## Publish to the public GitHub Pages site

`Publish Boosteroid catalogue to Pages` can publish after every successful
eligible **Build Boosteroid catalogue** run on main (relevant push, scheduled
refresh or any manual mode). It verifies that the exact source run and attempt
were validated and persisted on main, rechecks relevant source and input
fingerprints and rejects stale production artifacts. HTML-only publication pins
the production curated pair/price state and is not blocked by a pending raw
upload. PR artifacts and committed test outputs are always private.

1. In GitHub, create a fine-grained PAT owned by a maintainer with admin access and a verified email on the public repository. Select only `djebaz/boosteroid-catalogue`, with **Contents: Read and write**. Add it as the Actions secret `PAGES_PUBLISH_TOKEN` in the private `djebaz/list-boosteroid` repository and renew it before expiry.
2. Keep the public site's Pages source set to the root of `main`. The publisher validates the production schema, compares the complete document with the trusted viewer template, and checks for recognizable private-data patterns. This check is a safeguard, not a substitute for reviewing changes to the viewer or exported data.
3. If the public `index.html` differs, the workflow makes a normal push that changes only that file. No change means no commit. The workflow then checks the exact served bytes at [the public catalogue URL](https://djebaz.github.io/boosteroid-catalogue/). A failed verification can mean the commit was pushed but Pages has not deployed it yet; inspect the public Pages run before retrying.

To retry a transient publication or HTTPS verification failure, rerun the publisher while its source build is still current. If validation rejects the HTML, fix the source and start a fresh eligible production build. A newer successful production run supersedes older runs, even if the newer output did not need a public commit.

The publisher's summary identifies the source run, snapshot, public commit when known, and whether the served bytes were verified. A pushed commit with a failed HTTPS check is reported separately from a build that never reached the public repository. Manual HTML-only builds on main are eligible for public publication after successful production persistence; non-main previews are not.

## New first sorting

**New first** is the default in the existing Sort dropdown, ordering the selected dataset
by descending numeric Boosteroid ID, across both collections and all five views.
The sort respects search, filters and pagination, and is saved with the existing
viewer preferences. Direction is fixed for this option; other sorts retain their
direction toggle. Existing valid saved sort preferences override the default;
select Title for alphabetical ascending order. Boosteroid IDs approximate
addition order, not actual addition dates. Re-enabled entries may keep old IDs.
No CSV schema, payload or enrichment changes are required.

## Full-catalogue validation (11 December 2026)

- **Tested pipeline commit:** `ef0fba7deead11ab1d2a0450632f48a59eb24ded` (runs #17 and #18; preserve this exact reference).
- **Automated generator validation:** [standalone run 48862966765](https://github.com/djebaz/list-boosteroid/actions/runs/48862966765) and [run 48863336405](https://github.com/djebaz/list-boosteroid/actions/runs/48863336405) passed the five offline generator tests and repeated full builds with identical hashes. The 2,305-entry catalogue includes 1,619 Steam entries. The compact JSON reduced the uncompressed payload from 7,175,968 to 5,294,446 bytes (26.22%); HTML is 5,366,603 bytes. The first generation took 0.2751 seconds on the runner.
- **Enrichment integration:** [run #17](https://github.com/djebaz/list-boosteroid/actions/runs/48865439507) succeeded in 23 seconds; HTML generation took 0.3675 seconds. Data commit `debdceb51548ef83dc223ef98b3d3b2f3feb6ff6` added the HTML and updated provenance without changing either CSV or the cache. The existing ZIP uploaded successfully.
- **Deterministic repeat:** [run #18](https://github.com/djebaz/list-boosteroid/actions/runs/48866379208) succeeded in 21 seconds; generation took 0.3352 seconds. Data commit `60f49b688953c9b03325739e656371416b859792` changed only `run-provenance.json` (two additions, two deletions). All 3,213 cache files were validated and zero were added. Both runs generated and independently checked the same SHA-256: `48ec99722b1b1a9cbbe719f499b8451bbf75b19f34557ef4bf3fa378140e35eb`.
- **Owner validation, not automated:** the owner reported fluid search, filters and browsing with no noticeable latency on an older PC, and confirmed the full HTML catalogue works well on a physical iPhone. The owner accepted the revised UX. No formal per-interaction timing, device matrix or accessibility audit was performed.
- **Remaining verification:** standalone manual dispatch and production publication/no-op/stale-revision guards require main registration; feature-branch build and pre-merge data-branch fallback were exercised and correctly skipped publication ([PR run](https://github.com/djebaz/list-boosteroid/actions/runs/48864119583), [data run](https://github.com/djebaz/list-boosteroid/actions/runs/48864141341)). A direct curated-CSV-change trigger has not been separately exercised. Failure/timeout protection is source-reviewed, not re-tested by deliberate failure. The synthetic 3,000-record facet logic test is not a real 3,000-entry browser benchmark.

### Multi-store identity (PR #9)

The underlying CSV and JSON preserve one entry per Boosteroid ID. The shared `game_group_id` is derived from the canonical title and edition, not manual approvals. Related entries can be opened individually from the grouped result's detail view. The JSON is compact and uses the same positional rows as the embedded payload. HTML-only builds of a legacy CSV pair derive the group IDs without rewriting the input CSVs; the next enrichment emits the 43-column pair. Once migrated, mismatched group IDs or mixed schema versions fail validation.

### One result per game (grouped viewer)

The historical v2 implementation is described below. The current contract is game-first JSON v3, with Python-precomputed membership and shared metadata references, as specified in [pipeline architecture](architecture/pipeline.md#game-first-catalogue-model-approved-direction-issue-8). Existing group IDs are authoritative; no separate sharing eligibility list is required. The v3 implementation preserves the storefront-filter, price and navigation invariants below while resolving shared metadata at game level. Existing populated fields take precedence; shared sources are referenced, not copied. The viewer can still decode v2 without sharing. Both production outputs are v3; the publication validator checks membership and source references. Build metrics report v2/v3 sizes, potential mixed-group coverage, actual field gains, retained original values, still-missing fields and conflicting sources. For each shared field, these three coverage counts sum to the number of non-Steam entries with a grouped Steam sibling.

All five views (Cards, Compact cards, Table, Compact table and Prices) collapse the filtered storefront entries by `game_group_id` before sorting and pagination. Singleton entries have a distinct key. A group is eligible only when at least one entry independently meets all active filters; facets count distinct groups for each value. The representative is the matching Steam entry when present, otherwise the newest matching entry. Price and offer metadata come from this one representative, not combined store offers. Missing game metadata, including release date/status, content type, DLC count, age rating, Steam categories and all eight capabilities, falls back to the precomputed grouped Steam source irrespective of storefront filters. Known values (including false and zero) are retained. The existing shared metadata note records source fields; no new badges or warnings are added. Numbered Steam alternate header assets are accepted with the existing host and App ID safeguards. New first uses the highest matching Boosteroid ID in the group. Store icons show all known group storefronts, even under Steam-only filtering, and use real URLs when available; missing links open the corresponding entry's details. The detail dialog lists every group member and its own price, with navigation. CSVs and embedded/standalone JSON remain one row per original entry. Grouped result counts and pagination are game-level; raw catalogue entry counts remain visible in the header.

Both table views put storefront icons in a dedicated Stores column immediately after Price. Compact table keeps one visual line per row: long titles and price-source text truncate with full text available in tooltips, and unusually wide icon sets scroll horizontally within the Stores cell instead of wrapping. The Stores column stays visible at narrow widths. Both card modes instead show storefront icons on the cover, use single-line titles and aligned metadata slots; their price attribution is retained in tooltips and accessible labels.

Production page-size defaults: Cards 50, Compact cards 100, Table 200, Compact table 400 distinct games per page. Automatically saved older sizes are upgraded to the selected view's current default; explicitly selected valid sizes remain persistent across views and reloads. The small fixture-preview defaults are unchanged.

### Switching views without losing the current game

Switching between any of the five views preserves the visible game by grouped identity, even when automatic page sizes differ. The viewer opens the page containing that game and aligns the top of the card (including its cover) or table row below the sticky toolbar, as far as the page can scroll. The selected view button retains keyboard focus. If a simultaneous filter change removes the anchor, the previous result position is clamped to the available results. Explicit page size, search, storefront selection, filters and sort remain unchanged.

### Compact control hit areas

The compact warning and table storefront controls extend their clickable area without enlarging visible pills, labels or icons. The table storefront layout leaves enough space between neighboring hit areas for unambiguous taps, while retaining the existing scrollable overflow. Keyboard focus and the existing action of each control are unchanged.

### Header storefront filtering

The former All catalogue / Steam only selector is replaced by a Stores checkbox dropdown in the header. No selections means all stores; choose one or several with OR logic, counts show distinct matching games under the other active filters. The matching representative must independently satisfy storefront, search, price and other filters. Steam selection retains authoritative Steam membership, other stores use known URLs or explicit storefront title suffixes (including missing URLs), and unresolved entries remain selectable under Other / Unknown. Group icons still show all known offers, even if a different offer is selected. Store selections reset through All stores, removable chips, or Clear all. Click outside or press Escape to close the dropdown. No source or output schema changes.

### Missing metadata in result views

The four general-purpose result views omit unknown age, type, availability, release status, capabilities, warnings, unavailable prices, absent scores/year/counts and empty metadata badges. Known false capability values remain visible in capability-bearing listings; actual content warnings remain visible in all four views, even without an age rating. Blank fields do not imply unrestricted ages, no warnings or unsupported features. The details dialog and filter facets preserve missing/unknown information; Other / Unknown remains selectable and unidentified storefronts retain a compact generic icon opening their entry details. Real recognized external links are retained. The CSV and JSON data are unchanged.

Content-warning categories are based on supplied warning text, not game titles or inferred age ratings. Blood/gore, drugs, alcohol/tobacco, fear/horror, randomized purchases, mature content and online interaction are distinguished. The latter three include informational descriptors, not just age-related warnings. Regular cards show up to nine abbreviated or symbolic categories; compact cards show up to four; both tables show ten. Warning previews offer a detail-overflow button. Card previews stay on one line. Table warning badges can scroll within their cell in the wide layout and wrap in the [narrow table layout](#narrow-table-layout). Original warning text and opaque descriptor IDs remain available in details; unmapped descriptors remain Other warning. No category is an official age rating.

Warning badges retain semantic hue families throughout the four views and detail dialog: red for violence, burgundy for blood/gore and self-harm, dusky grey-purple for fear, plum for nudity/sexual content, olive for substances, cool slate for language/discrimination/mature content, amber for purchases/gambling, and neutral grey for medical/online/other. All 28 warning categories have unique integer priorities on the 0–30 scale, with 9, 19 and 27 reserved. Intensity uses one shared rule: floor(priority / 3) × 0.10 + (priority mod 3) × 0.01. This provides visible steps every three points and smaller distinct intermediate values, with background lightness 7–32%, border 20–75% and foreground 69–96%. Steam descriptors retain related hues, higher chroma and distinct monochrome SVGs but no longer override brightness with fixed colors. Warning tooltips and accessible names retain exact priority. PEGI and explicit required-age pills use the same scale in their existing blue family, based on the stated numeric age normalized from 0–20 to 0–30 for styling only; source labels, filters and the age contribution to the warning score are unchanged. The icon guide uses the same class helper as the listings and details. The intensity reflects editorial priority, not an official severity or age classification; badge labels, filter values and focus/selection outlines remain intact. The expanded scale assigns distinct priorities to previously tied categories and changes some relative priorities. The new category weights can change warning scores and sort order; the scoring formula, six-times-age weighting, taxonomy and output schemas are unchanged.

Abbreviated warning badges use a wide monochrome SVG dollar symbol for in-game purchases and a dollar with question mark for randomized purchases; gambling retains `G`. The icon guide uses the same symbols, while detail labels remain full text. All three share the amber commerce palette. Drugs and alcohol/tobacco use muted olive instead. Full labels and filter semantics remain unchanged.

Both table views allocate more space to Age / warnings and less to Stores and Capabilities. The five visible capability fields are controller support, single-player, multiplayer, co-op and PvP; local, online and split-screen remain in details, regular cards and filters. Known age labels such as PEGI 13 or Required age 18+ appear as numbers only in tables, preserving full source values and filter tooltips. Tables show up to ten warning badges plus overflow; the warning and storefront groups wrap in the narrow table layout. Card rendering has its own density rules described below.

Listing density refinement: Type and Collection are omitted from all four result views but remain in details and filters. Offer availability is an icon-only pill in regular cards and the short `Avail.` table column (36 px), with source value, tooltip and filter action retained. Unknown acquisition status is blank in listings unless an explicit coming-soon flag is available. Details, offer facets, active chips and accessible labels translate internal acquisition codes to plain English while retaining the original filter values. Missing prices are explicitly labelled Price unavailable in details and related storefront entries; known free and known unavailable offers remain distinct. The icon refers to acquisition evidence, not Boosteroid playability. The Stores column reserves exactly three 20 px icons, two 2 px gaps and 6 px cell padding (70 px total) in the wide table layout, with extra offers scrollable. Capabilities reserves 150 px in regular tables and 140 px in compact tables (132 px at narrower visible breakpoints), accommodating five icons, gaps and padding. Existing responsive visibility breakpoints remain; regular cards keep all eight capability fields, while compact cards omit the capability footer, release year, Metacritic score and offer availability entirely. Both card modes omit the standalone price-source label for grouped games; price attribution remains in the price row tooltip and accessible label, and storefront icons and member-specific details remain available. Language and Discrimination are omitted from listing warning badges and overflow counts, but remain in details and filters. Nudity and sexual content use stronger genre-like purple, violence and blood/gore use stronger red/burgundy, and the social warning family uses cool slate instead of taupe to distinguish it from gold commerce. No data or schema changes.

### Content-warning display importance

Each warning category has an internal, deterministic, unique importance level (30–0). The text-derived mapping is: 30 photosensitivity (medical risk); 29 sexual violence/assault; 26 torture; 25 child/domestic abuse; 23 self-harm; 22 animal cruelty; 21 sexual content; 18 extreme violence; 17 blood/gore; 16 psychological/body horror; 15 violence; 14 fear/horror; 13 nudity; 11 drugs; 10 gambling; 8 randomized purchases; 7 alcohol/tobacco; 5 mature content; 4 other warning; 3 ordinary purchases; 2 online interaction; 1 language and 0 discrimination (details and filters only). Steam descriptor priorities are specified below. This is a display preference, not official age classification, a medical assessment or an objective ranking of distress. Regular cards display at most nine warnings, compact cards four, and both tables ten; the priority order is independent of source ordering. Language and discrimination remain detail/filter only. Overflow opens full detail. The guide documents the levels. Specific categories use explicitly supplied text, with a bounded negation heuristic for clear negative lists; original wording is preserved and ambiguous phrasing can still require review. No data or schema changes.

Photosensitivity uses a compact, monochrome SVG lightning-bolt symbol in all four listings and the icon guide, with a neutral medical badge palette distinct from gold commerce. Details retain the full text label; the filter value is unchanged and the display priority is 30. No emoji rendering or external icon dependency.

Selected content-warning values use AND within their facet: all selected descriptors must occur on the same eligible entry. Warning facet counts show the distinct games remaining after adding each candidate to the current selection. Other facets and storefront selection retain OR within their dimensions. The shared predicate also governs result and storefront counts. The toolbar Warning score sort defaults to descending and supports reverse direction and saved preferences. The score combines distinct detected categories' 0–30 priorities on the representative matching entry (with Steam descriptor overlap reconciled), not just the visible badges, plus six times the explicitly supplied PEGI or required age. Missing components contribute no points, but are not evidence of safety; entries with neither component have unknown scores and sort last in either direction. A known zero-priority category alone scores zero; language contributes one point but remains details/filter only. The detail view shows the category and age point contributions separately, marking absent components unknown. No cross-store aggregation, no data/schema changes, and no implication of an official age or safety rating. Full score appears in details.

### Steam mature-content descriptors

The viewer decodes the explicit `Steam content descriptor IDs:` tail already exported in `content_warnings`, including pipe-separated numeric continuations. Mapping follows [Steamworks EUGCContentDescriptorID](https://partner.steamgames.com/doc/api/ISteamUGC#EUGCContentDescriptorID), corroborated for the Store appdetails field by [independent Store API analysis](https://fredericksen.substack.com/p/steam-video-game-ratings-and-mature) and cached source wording. The official enum documentation is for UGC, not an explicit Store API contract. Current data contains IDs 1, 2 and 5; IDs 3 and 4 are supported but absent from this snapshot. Raw descriptor IDs (including unknown IDs and pipe-separated numeric continuations) remain in the data for classification and diagnostics, but are omitted from visible detail prose. Recognized labels, human-readable source warning notes and warning filters are unchanged. The updated descriptor priorities can change scores; the overlap rules are unchanged. Unknown-only IDs still display the existing unknown warning state. The five source-specific categories use distinct monochrome SVG symbols and related purple/red/slate palettes: 1 some nudity/sexual content (12, eye), 2 frequent violence/gore (20, crossed weapons), 3 adult-only sexual content (28, lock), 4 frequent nudity/sexual content (24, eye-plus), 5 general mature content (6, shield). All participate in warning filtering and priority previews, with abbreviated/SVG listing badges and full labels in details and the icon guide. The score uses the larger of the existing summed text-category points or strongest Steam descriptor priority for each overlapping family (sexual: nudity/sexual content; violence: violence/blood-gore/extreme violence; mature: mature content). Independent warnings and age weighting remain additive; overlapping Steam sexual tiers never stack. This is an editorial heuristic, not an official rating. No CSV/JSON changes.

Compact card alignment: storefront icons overlay the upper-right cover corner as separate controls; titles are single-line with ellipsis and full accessible title. Price, genre, tag and warning slots reserve consistent heights even when empty. The genre row merges Boosteroid and Steam genres by case-insensitive trimmed display label, keeping one original facet/value per label (favoring an active genre facet when duplicated). The tag row excludes labels already represented by genres and deduplicates its own labels. Each metadata row previews two distinct values plus a detail-overflow button. Warnings retain four abbreviated badges plus overflow. These changes are display-only: source facets, selection semantics and complete details are retained.

Regular card alignment: the two card modes share the cover overlay and display-only metadata deduplication. Regular cards reserve a single-line title, price with adjacent availability, a year/score/recommendations/age row, three separate genre/tag/warning rows, a three-line description and the capability footer. Each genre and tag row previews five distinct values plus overflow; warnings preview nine abbreviated or symbolic badges plus overflow. Regular cards are capped at five columns based on the actual results width, retaining responsive fewer-column layouts on narrower screens and unchanged font sizes. Both card bodies use an explicitly width-constrained single grid track so long titles ellipsize inside the card and metadata scrolling stays within its own row. Empty metadata rows retain alignment. The price-source tooltip and accessible label are retained; all full metadata and filter values remain accessible in details and facets. Compact cards and tables keep their existing limits and presentation.

## Final PR #9 validation and styling baseline (2026-12-12)

The latest runtime implementation is `ca039f15c80b1f03b055a65c88201da56e49e2f1`. Its [offline checks](https://github.com/djebaz/list-boosteroid/actions/runs/48916830089), [Orion extension build](https://github.com/djebaz/list-boosteroid/actions/runs/48916829950) and [full HTML generation](https://github.com/djebaz/list-boosteroid/actions/runs/48916824489) passed. The owner-dispatched [enrichment run 48916843665](https://github.com/djebaz/list-boosteroid/actions/runs/48916843665) succeeded; private data commit `cab213d36ab8eeb53c5b7ae04756fa005368538d` records this pipeline commit in run-provenance.json (2,306 rows and unique IDs). The earlier full-catalogue grouping regression recorded 1,620 Steam entries, 1,896 unique games, 354 groups and 764 grouped entries; those figures are evidence from the earlier validated snapshot, not a new coverage measurement.

Desktop visual review: owner accepted the latest card/table refinement and purchase glyph appearance. Selected pills and capability buttons preserve their base semantic hue via brightness(1.8) saturate(1.45) and an existing 1 px near-white border; keyboard focus retains a separate cyan outline. Active filter removal chips use matching semantic classes. No exhaustive functional or accessibility audit is implied. Earlier physical iPhone viewer acceptance does not validate the latest grouped/refined viewer; that smoke test remains open. The latest public index.html blob did not match the latest private HTML at review time, so exact-head public publication is unverified. No new metadata or artwork reuse is enabled.

Production Steam sibling reuse is outside PR #9 and will be implemented in a separate PR under issue #8; native Boosteroid discovery is closed with native artwork excluded and createdAt deferred.

## Readable long descriptions (PR #11)

The curator converts cached Steam `about_the_game` (falling back to `detailed_description`) into normalized text with paragraph breaks, explicit line breaks, headings on separate lines and unordered bullets or sequential ordered-list numbers. List markers are emitted only when actual item text arrives, so nested paragraphs and leading source whitespace do not detach a marker; empty items are skipped. Incidental source whitespace is collapsed. Script/style content is ignored, and all source attributes, links, images and other markup are stripped. Short descriptions remain compact.

Long descriptions with heading or emphasis styles use the existing string field with the prefix `@boosteroid-description-v1` followed by a newline. Text is entity-escaped and styled runs are enclosed in fixed `major`, `minor`, `bold`, `italic` or `bold-italic` tokens. These are a data format, not trusted source HTML. H1/H2 map to major headings, H3–H6 to minor headings, B/STRONG and I/EM to emphasis; heading style takes precedence over inline emphasis. The viewer maps only complete recognized tokens to fixed local markup, escapes every text fragment (including unexpected tags), and searches decoded text without format tokens. Legacy plain-text descriptions remain escaped and readable. No CSV columns or JSON fields change; quoted CSV and JSON preserve newlines.

The detail view uses `white-space: pre-wrap` and the full available section width (no 100-character cap). The full description remains scrollable, without a Read more control. The final catalogue-owned typography is:

| Source formatting | Viewer treatment | Size relative to description body | Font weight | Color |
| --- | --- | --- | --- | --- |
| H1/H2 | Major heading | 105% | 650 | `#a5bddd` |
| H3–H6 | Minor heading | 100% | 650 | `#91acc9` |
| B/STRONG | Inline strong emphasis | 100% | 650 | `#91acc9` |
| I/EM | Inline italic emphasis | Inherited | Inherited | Inherited |

Combined bold and italic uses both emphasis styles. Headings share line-height 1.3 and letter-spacing 0.01em. The muted steel-blue palette distinguishes headings and strong emphasis without competing with brighter catalogue accents. Ordinary body text remains unchanged.

### Rebuild and validation

Regenerate previously flattened or plain-text curated descriptions from the saved appdetails cache to recover formatting; rebuilding HTML alone cannot reconstruct lost styles or paragraph boundaries. No additional collection is required for this conversion. Once the curated data contains the versioned format, CSS-only refinements require only an HTML rebuild, without re-enrichment or Steam API calls.

The owner confirmed the corrected list formatting at `e6e46ec`, subsequently confirmed rich-text rendering worked, and accepted the final muted-blue typography after the inline-emphasis color refinement at `9d6aaa70c09734c310e3089772761f22d24f38a1`. The [offline GitHub Actions checks](https://github.com/djebaz/list-boosteroid/actions/runs/48925372659) passed for that runtime commit. This records targeted owner visual approval and automated offline validation separately; it is not an exhaustive desktop/mobile compatibility or accessibility audit, nor proof of exact-head public publication. No local tests or new test cases were run/added for PR #11.

### Numeric range editing

Price, release year and Steam Metacritic ranges validate as the user edits them. An inverted pair or invalid numeric value displays an inline error associated with both inputs and leaves the last valid predicate, counts and active chip unchanged. Correcting a bound applies the new valid range; zero and equal bounds remain valid, and blank bounds are unbounded. Removing a range resets only that range's inputs and error; Reset all clears every range and draft.

Mobile input focus: the main search, facet searches and numeric range fields use 16 CSS px text at viewport widths up to 900 px or on devices with a coarse primary pointer, preventing iOS automatic focus zoom at the default scale. The viewport remains user-scalable; desktop-wide fine-pointer styling and filter behavior are unchanged. Physical iOS keyboard and viewport behavior require device validation.

### Narrow table layout

At results-container widths up to 899 CSS px, Table and Compact table display each game in two bands: the full-width title, then price, storefronts, age/warnings and other fields that fit the available width. Titles wrap at normal word boundaries and can break long unbroken words; they open the existing full details dialog. Tiny cover and cover-preview controls are omitted at these widths. Store and warning badges wrap within the row instead of requiring horizontal scrolling; exceptionally rich rows may occupy more than two physical lines. At 600–899 px, year, score, offer availability, metadata and five key capabilities remain visible. Below 600 px, the price, stores and warning band takes priority; all other fields remain in details. The existing note identifies Table or Compact table and says “Open a game for all fields.” The view buttons remain compact. Desktop layouts, card density, warning preview counts, filters and data contracts are unchanged. The warning-score sort can rank games differently because of the updated weights.


## Prices view and history

**Prices** is the fifth switcher option, after **Compact table**. It uses the same search and filters. Each row shows the game, storefronts, current price, discount when present and a small **History** chart. The primary price and discount come from the cheapest comparable offer among matching storefront entries; price sorting and ranges still use matching offers. On mobile, storefront appears under the game name and discount under the price; the toolbar uses an icon-only Filters button, a compact single-store label and the existing count for multiple stores. Missing price or history uses a muted placeholder without shifting the columns.

The sparkline, detail chart, legend and timeline compare saved Steam and Xbox PC observations (France, EUR) from the same game group, regardless of the storefront filter. Selecting Xbox alone still makes the primary price and discount Xbox-only; a Steam curve may appear alongside it. The game detail also shows comparison prices with their own storefront links. If another storefront has no recorded purchase price, it gets no curve; Game Pass is not a free purchase.

**Price updated** still sorts recorded price updates from matching offers, not chart interpolation. The Prices column shares one UTC-day axis across all rows: its right edge is the latest embedded observation and its left edge is the later of the catalogue's first observation and 30 days before the right edge. Missing history uses a placeholder.

Charts connect the shared catalogue dates with straight segments. On a shared date without a new recorded value, the chart carries the last known price forward for drawing only. For example, an offer recorded low on 15 Dec and high on 21 Dec stays flat through the shared 17 Dec date, then rises diagonally to 21 Dec. The 17 Dec display value adds no marker, stored observation or timeline entry and does not imply the storefront reverified the price then. A single observed price can appear as a flat line across the visible period; an Xbox trace may start visually at the first displayed Steam observation. Neither extension adds a timeline entry.

The detail chart shows the full available saved history after the price, tags and description, before the release fields. The collapsed **Price timeline** control opens the actual recorded dates and values directly below the chart. Steam traces run from purple to blue and Xbox traces from darker green to lime, with no filled area. Both charts use data already embedded in the standalone HTML; the storefront comparison does not change collection, storage or the generated-data contract.
