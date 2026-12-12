# Boosteroid catalogue viewer — UX/UI and implementation guidelines

**Status:** Implemented and owner-validated on 11 December 2026 for [issue #4](https://github.com/djebaz/list-boosteroid/issues/4). Reference findings below are retained as design history; sections 5–8 describe the final implementation and validation boundary.  
**References reviewed:** `djebaz/hentscrap`, `djebaz/carrouf-promo`, `djebaz/FluxGymTrain` (Civitai explorer) and `djebaz/p0rnClassColab` (V16 HTML gallery and color gallery), main branches, 11 December 2026. Findings are based on source and documentation review, not visual or device testing. The agreed decisions below supersede earlier candidate directions in the reference findings. The earlier revised viewer was accepted on desktop and a physical iPhone; the latest grouped/refined viewer has desktop owner visual acceptance, with current-head physical iPhone smoke still outstanding.

## 1. Agreed product direction

- Browse the existing curated game data, not a new enrichment pipeline. Preserve the full 42-field schema and expose both the full catalogue and the Steam-only scope.
- Four interchangeable views: Cards, Compact cards, Table, Compact table. Search, filtering and sort state remain consistent across all views. Click sortable headers to change sort direction.
- Responsive, pleasant, information-dense presentation for desktop and mobile, with access to complete game details from every view.
- Boolean and categorical information should use compact, meaningful visual representations where appropriate, without conflating false and unknown.
- Generate a standalone HTML document in the separate HTML-only workflow for manual and template/data-change builds; publish fixed-name HTML to catalogue-data from production builds. HTML is also generated and verified inside the existing enrichment workflow after successful curation and before the four-file output commit and ZIP. No additional collection requests.
- GitHub Releases automation is a possible separate improvement, not part of this issue.

### 1.1 Owner-aligned UX/UI decisions (11 December 2026)

| Area | Agreed direction |
| --- | --- |
| Theme | Dark only; no light theme or system-theme switching in the initial viewer. |
| Visual identity | Prefer the p0rnClassColab V16-inspired near-black/charcoal palette with turquoise primary accent over the other three reference styles. Final tokens and component styling are defined in viewer.css. |
| Capability flags | Use a compact, consistent SVG icon vocabulary in regular cards, both tables and details, with colored icons for true, greyed-out icons for false, and a distinct unknown indicator (for example, a question mark). Do not restrict cards to an arbitrary three metadata items. |
| Enums | Use compact rectangular badges with short labels or recognizable icons where appropriate. Use consistent semantic colors and explain abbreviations. |
| Interaction | Capability icons, enum badges and tags are filter shortcuts. Activating a shortcut adds its represented value to the existing filters rather than replacing unrelated selections. Active filters are visible and individually removable; provide a clear-all action. |
| Filter semantics | OR within one multi-select facet except content warnings, which use AND; AND between independent facets. For example, RPG OR Strategy, AND controller support, AND online co-op. No configurable per-facet AND/OR operator in the first version. |
| Mobile filters | Full-height drawer instead of separate bottom pop-ins; preserve the browsing context and provide an explicit close action. |
| Covers | Remote URLs with lazy loading and a graceful fallback. No cover downloads or Base64 embedding during normal generation; optional offline image support is deferred. |
| Pagination | Client-side pagination for a catalogue of more than 3,000 entries. Load metadata once, search/filter/sort the full selected dataset, and render only the current page in the active mode. Avoid infinite scrolling initially. |

Production default page sizes are 50 (Cards), 100 (Compact cards), 200 (Table) and 400 (Compact table), with adjustable sizes, numbered pages and first/last/previous/next navigation above and below results. Explicit fixture-preview mode offers smaller demonstration sizes for ten records.

### 1.2 Prototype history and validation scope

The historical [standalone prototype](https://github.com/djebaz/list-boosteroid/blob/preview/issue-4-catalogue-viewer/devdocs/boosteroid-viewer-prototype.html) used ten actual curated records (eight Steam and two non-Steam) for iterative UX review. The separate preview branch is retained; the temporary generated copy in the implementation branch is removed. Use the generator's explicit `--preview` mode for local fixture review, or the full published catalogue for acceptance.

The owner confirmed the revised full-catalogue UX, fluid search and filtering on an older PC, and operation on a physical iPhone. Detailed automated evidence, exact tested commit and remaining workflow verification are recorded in [viewer build notes](boosteroid-viewer-build.md).

## 2. Reference findings: hentscrap

| Observed reference pattern | Guideline for Boosteroid |
| --- | --- |
| Dark navy background (`#0a0f18`), layered translucent surfaces, subtle blue/purple radial gradients, restrained amber (`#f59e0b`), blue (`#60a5fa`) and lavender (`#c084fc`) accents. | Use as a candidate visual foundation, with a consistent semantic token palette rather than copying individual component styles blindly. |
| Rounded panels (18px/12px/8px radii), subtle borders, muted text and sticky toolbar. | Retain visual hierarchy, persistent access to essential controls and restrained decoration. Make toolbar more compact on small screens. |
| Dataset scope selector, search, reset, summary counts and selected-facet chips. | Shared All/Steam scope, instant search, active filter chips with clear/remove actions and matching-game count. |
| Desktop three-column composition: filters, content, inspector; responsive breakpoints at 1360px and 980px. | Adapt to a catalogue: allow maximum width for results; collapse filters into a drawer on smaller screens; open details as a sheet or full-screen view on mobile. These are proposals, not proven mobile behavior. |
| Clickable metadata chips, inline SVG icons using `currentColor`, hover preview and selected-item inspector. | Provide filter shortcuts, compact capability icons, full details on click/tap, optional desktop hover previews that are never required to access information. |
| Separate Python report builder, HTML template, CSS theme and vanilla JS source. | Maintain separate source assets and a simple Python generator; embed them in one distributed HTML file. |
| Frozen-data browser report loads a sibling `.data.js` payload rather than fetching JSON from `file://`. Local thumbnail cache with remote URL fallback. | Avoid runtime fetches for catalogue data: embed one payload directly. Keep cover URLs remote and lazy-load initially, as agreed; provide graceful fallback. |

The actual Hentscrap dashboard and genre atlas are analytical relationship explorers. Their cluster walls and matrices are not implementations of the four requested catalogue modes. Do not import the analytical charts or domain-specific data processing into this PR.

Reference files: [dashboard CSS](https://github.com/djebaz/hentscrap/blob/main/src/hentscrap/reporting/themes/dashboard.css), [dashboard template](https://github.com/djebaz/hentscrap/blob/main/src/hentscrap/reporting/templates/dashboard.html), [dashboard JS](https://github.com/djebaz/hentscrap/blob/main/src/hentscrap/reporting/static/dashboard.js), [Python generator](https://github.com/djebaz/hentscrap/blob/main/src/hentscrap/reporting/dashboard.py), [dashboard plan](https://github.com/djebaz/hentscrap/blob/main/devdocs/plans/2026-04-20-frozen-dashboard.md), [visualization examples](https://github.com/djebaz/hentscrap/blob/main/devdocs/dataviz_examples.md).

## 3. Reference findings: Carrouf Promo

The production HTML export is a closer reference for the listing/table view. The separate extension popup is useful as a design-system reference, not as the catalogue layout.

| Observed reference pattern | Guideline for Boosteroid |
| --- | --- |
| Compact table with declarative column definitions, alternating dark row surfaces, fine separators, hover highlighting and small thumbnails (32px in the production export). | Define a shared field registry (label, type, formatter, sort key, visibility by mode); make compact table genuinely denser without removing access to game details. Use consistent image aspect ratios and row spacing. |
| Clickable headers and a sort dropdown synchronized to the same key/direction; arrows show active sort; keyboard Enter/Space activates headers. | Reuse the interaction pattern in both table modes and expose the same sort state in card views. Use accessible sort buttons and `aria-sort`; compare typed numbers/dates rather than formatted strings. |
| Multi-select category dropdown with All/None, clearable product search and visible result count. | Extend the pattern to genres, Steam tags, availability, collection and capabilities; show active filters and counts. Propose searchable facets for large tag lists. |
| Grouped Initial/Promo price headers, emphasis on current price, muted original price and distinct savings indicator. | Show current EUR price prominently, original price when discounted and discount percentage alongside. Distinguish Free from zero/missing/unknown; keep price comparisons on the same currency basis. |
| Remote thumbnails with native `loading="lazy"`, missing-image handling, links opening in a separate tab. | Reuse lazy loading and safe links; improve on hidden failed images with a consistent placeholder. Do not download or base64-embed all covers in the default generator. |
| Deep violet gradient shell, layered dark surfaces, warm amber/magenta accent language, compact typography; token-based design guidelines in `devdocs/design.md`. | Consider a restrained synthesis with Hentscrap's navy theme; choose one coherent palette, common spacing/radii and consistent control/focus states. This is an earlier candidate; the owner subsequently preferred the V16-inspired palette. Use system fonts; no bundled proprietary font files. |
| Export-time data projection shared with CSV, with standalone HTML containing CSS and JS; no database migration for presentation. | Reuse the existing curated data contract and create a presentation layer only. Maintain clear separation between source data, normalized display values and UI state. |
| Table is horizontally scrollable with a 1200px minimum width; no dedicated small-screen catalogue layout in this exporter. | Do not treat it as evidence of mobile responsiveness. Keep horizontal scroll inside the table only; provide appropriate card density and mobile filter controls. |
| Production code pre-renders rows and sorts/reorders DOM nodes, then hides rows that fail filters. | Useful simple baseline, but do not duplicate thousands of DOM nodes across four views. Filter and sort a shared data model, render only the active mode, and consider bounded rendering if profiling warrants it. |
| Static markup regression tests verify generated controls and expected sort/filter wiring. | Add equivalent generator tests plus behavioral/browser validation; string matching alone does not prove the interactions work. |

Reference files: [HTML exporter](https://github.com/djebaz/carrouf-promo/blob/main/src/export/html-export.js), [export generator](https://github.com/djebaz/carrouf-promo/blob/main/src/export/generator.js), [interactive export regression test](https://github.com/djebaz/carrouf-promo/blob/main/tests/unit/html-export.test.js), [design guidelines](https://github.com/djebaz/carrouf-promo/blob/main/devdocs/design.md), [export design mockup](https://github.com/djebaz/carrouf-promo/blob/main/devdocs/export_html_template/Carrefour%20Promotions%20Table.dc.html).

## 4. Reference findings: FluxGymTrain — Civitai / Krea2 LoRA Explorer

This is the closest reference for the card views and the offline Python-to-HTML architecture. The maintained explorer is a data-free HTML template with inline CSS and vanilla JavaScript; the offline generator inserts the canonical registry as an `application/json` script payload. The separate network visualization is not a dependency of the explorer and is not relevant to the Boosteroid scope.

| Observed reference pattern | Guideline for Boosteroid |
| --- | --- |
| Neutral charcoal palette (`#17191c` background, `#22252a` panels, `#292d33` elevated surfaces), cyan `#7dcfff` active accent, lavender `#bb9af7`, muted gray and semantic green/amber/red; system font fallback and 14px card radius. | Third candidate visual direction: restrained gaming-library styling, with cover art providing most of the visual color. This is an earlier candidate; use the selected V16-inspired direction rather than combining palettes indiscriminately. |
| Responsive CSS grid using `repeat(auto-fill, minmax(290px, 1fr))`, 14px gaps, fixed-aspect cover region (`1.18 / 1`), `object-fit: cover`, title, wrapped metadata chips, two-line text clamp and action row. | Use a shared card component with explicit regular/compact variants, stable image geometry, controlled text overflow and readable metadata. Choose the cover ratio from the actual game artwork rather than copying the LoRA preview ratio. |
| Sticky translucent toolbar with search, multiple native selects, sort and result count; header statistics. At 850px, header stacks and controls become two columns; at 520px, controls and cards become single-column. | Adopt adaptive grid behavior and shared controls, but avoid keeping every filter permanently visible in a tall sticky stack on phones. Prefer a compact mobile toolbar and collapsible filters. The reference does not establish real-device usability. |
| Native `dialog` detail view, sticky detail header, responsive two-column-to-one-column metadata layout, grouped sections, key/value rows, long-value wrapping and close/backdrop interaction. | Reuse progressive disclosure and semantic detail groups; adapt to a desktop inspector or modal and a near-full-screen mobile detail surface. Ensure keyboard focus restoration, accessible close action and independent scrolling. |
| Embedded canonical registry; browser filters and sorts the underlying data array before rendering cards; explicit unknown states and separate numeric/date formatting; query parameter `q` can initialize search. | Strong precedent for one typed catalogue model, one shared filter/sort engine and four renderers. Consider optional shareable query state later; local file opening must work without fetching a separate JSON file. |
| Ordinary generator uses only Python standard library, no network/credentials; validates exactly one template placeholder and uses a dedicated script-safe JSON serializer. Generated HTML is not hand-edited. | Follow this generation architecture, with separate reviewable assets where useful, a validated insertion contract and safe JSON serialization. Keep the existing CSVs authoritative; do not introduce a competing registry output unless necessary. |
| Explicit optional cache downloads only the first image per item; URL-hash filenames, existing-file reuse, original bytes retained, 600px-wide JPEG thumbnails without upscaling, separate full-size JPEGs, remote fallback, two workers and a failure report. Ordinary generation remains offline. | Useful precedent if an optional offline cover bundle is desired later. For the initial viewer keep remote lazy-loaded covers and placeholders; do not add downloads or mandatory sibling files to the existing enrichment workflow. A sidecar cache is not equivalent to embedding images in one HTML. |
| Historical snapshot: 714 entries and roughly 11 MB of embedded UI metadata; all matching cards render at once with lazy image loading. Documentation identifies separate detail payloads as a possible future improvement. | Avoid assuming lazy image loading solves DOM or payload costs. Embed only the actual curated data once, measure at full Boosteroid scale, and render only the current page, as agreed. Maintain the standalone file requirement. |
| Python fixture/contract tests and a Node VM DOM-stub check execute inline UI logic offline (filters, counts, sorting, details, escaping and graph fallback). | Go beyond static string checks: exercise typed filtering, sorting, scope membership, missing values and view-state preservation in offline behavioral tests. Keep physical iPhone and desktop browser acceptance separate. |

Do not copy the Civitai-specific classification, graph, model download, authentication or raw archive link logic. The explorer has one card layout, not the four requested views. Its optional cache has a fixed default output directory and documented repair/retry limitations; it is a useful architectural example, not a production-ready cache to transplant. No generation or browser performance benchmark was run during this review.

Reference files: [README](https://github.com/djebaz/FluxGymTrain/blob/main/scripts/civitai/README.md), [workflow documentation](https://github.com/djebaz/FluxGymTrain/blob/main/scripts/civitai/WORKFLOW.md), [explorer template](https://github.com/djebaz/FluxGymTrain/blob/main/scripts/civitai/templates/krea2_explorer.html), [offline pipeline](https://github.com/djebaz/FluxGymTrain/blob/main/scripts/civitai/krea2_pipeline.py), [optional image cache](https://github.com/djebaz/FluxGymTrain/blob/main/scripts/civitai/krea2_image_cache.py), [HTML behavioral contract](https://github.com/djebaz/FluxGymTrain/blob/main/scripts/civitai/test_krea2_html_contract.cjs).

## 4.1. Reference findings: p0rnClassColab — V16 gallery and color gallery

The fourth reference supplies the strongest precedent for display-mode switching and bounded rendering. The following findings were recorded during the earlier source review; no benchmark or browser validation is claimed.

| Observed reference pattern | Guideline for Boosteroid |
| --- | --- |
| Near-black background, charcoal surfaces, turquoise accent, semantic green/grey boolean states and colored metadata categories. | Primary visual reference selected by the owner. Keep a coherent semantic token system; verify exact colors and contrast in the interactive prototype. |
| Detailed cards, compact cards and gallery layouts. | Reuse the shared layout/state concept, not the domain-specific gallery content. Boosteroid retains its four agreed modes, including both tables. |
| Configurable pagination and first/previous/next/last controls. | Adopt client-side pagination and render only the current page; keep filtering and sorting global. |
| Debounced search and scheduled rendering. | Coalesce rendering work, debounce text input and update the shared data-derived state before rendering; benchmark against the full catalogue. |
| Responsive breakpoints at 1200, 720 and 520px, with mobile-adapted popovers. | Useful precedent, not evidence of Boosteroid device compatibility. Prefer the agreed full-height filter drawer on mobile; validate touch interactions. |
| Optional Base64/compressed JPEG images, embedded or separate data scripts and ZIP packaging. | Retain single-file HTML with embedded metadata, but use remote lazy-loaded covers initially. Offline embedding is deferred. |
| Color gallery dynamic facet counts, multi-select filtering and adjustable card sizes. | Consider useful counts and density controls; exact behavior and card sizing remain open unless already agreed. |

Reference files: [V16 gallery generator](https://github.com/djebaz/p0rnClassColab/blob/main/notebooks/generate_html_gallery_descriptions_static_v16_header_zindex.py), [color gallery](https://github.com/djebaz/p0rnClassColab/blob/main/src/image_classifier/reporting/color_gallery.py), [HTML gallery generator](https://github.com/djebaz/p0rnClassColab/blob/main/generate_html_gallery.py).

## 5. Implemented UX architecture

**Global toolbar:** scope selector, search with clear action, match count, view mode, sorting and filters. Keep essential controls reachable while scrolling; avoid a tall persistent header on mobile.

**Result views (information hierarchy):**

| Mode | Intended presentation |
| --- | --- |
| Cards | Up to five columns; larger cover with top-right storefront icons, single-line title, price/availability, year/score/recommendations/age, aligned genre/tag rows (five distinct values each), nine abbreviated warnings, three-line description and capability icons. |
| Compact cards | Cover with top-right storefront icons, single-line title, price and three fixed-height rows for distinct genres, tags and abbreviated warnings. No year, Metacritic score, availability, separate price-source label or capability footer. Optimized for aligned scanning. |
| Table | Thumbnail/title plus selected comparable fields such as price, release, score and capabilities; sortable headers. |
| Compact table | Spreadsheet-style single-line rows, no inline cover images, and a small cover-preview icon where artwork exists; same sortable data fields as Table. |

The field visibility matrix below records the current alignment baseline. Group related fields rather than displaying all 42 as separate columns. The eight technical metadata fields are internal-only and must never be exposed in any listing or detail view. Long descriptions belong in details. Keep Steam-specific fields visibly unknown/not applicable on non-Steam entries when unavailable.

**Filters:** combine different dimensions with AND and values within a multiselect facet with OR, except content warnings which require all selected values (AND). Clicking icons, enum badges or tags accumulates filters; individual active chips can be removed. Treat Steam genres, Boosteroid genres and Steam tags as separate source dimensions unless an explicit mapping is agreed. Include numerical ranges for price and score where meaningful. Make unknown values distinguishable from false and zero. Reset clears search, selected categorical filters and numeric ranges; it preserves display mode, dataset, sort and page-size preferences.

**Details:** use a single shared, richer detail view with cover, title, descriptions, developer/publisher, release month and year, pricing, genres, tags, categories, capabilities, content warnings, ratings and an external store-link icon. Do not display technical/provenance fields or add a technical metadata section. Keep the browsing position on dismissal. A wide desktop dialog (up to 1,080px) and full-screen mobile dialog. Use accessible SVG capability icons with names or tooltips; never rely on color or hover alone.

### 5.1 Field visibility and display conventions (owner review, 11 December 2026)

The following 42-field matrix records the final display hierarchy, including the owner's explicit corrections. It is based on the [curated CSV contract](guides/enrich_boosteroid_csv.md). A dash means the field is not displayed in that view. Table and Compact table share the same data fields; Compact table replaces inline cover thumbnails with an optional preview icon and uses spreadsheet-style row density. The common detail view is shared by all four modes. Table fields listed here apply at sufficient width; narrower layouts prioritize title and current price, with secondary columns accessible in details. See the responsive refinements below.

| CSV field | Cards | Compact cards | Table | Compact table | Shared detail |
| --- | --- | --- | --- | --- | --- |
| **Identity and presentation** | | | | | |
| `title` | Title | Title | Title | Title | Game title |
| `cover_image` | Cover | Cover | Thumbnail | Preview icon only | Cover |
| `developer` | — | — | — | — | Developer |
| `publisher` | — | — | — | — | Publisher |
| `short_description` | Truncated | — | — | — | Full short description |
| `long_description` | — | — | — | — | Full long description |
| `release_date` | Year | — | Year | Year | Month and year |
| `content_type` | Badge | Badge | Badge | Badge | Badge and label |
| `boosteroid_collection` | Badge | Badge | Badge | Badge | Badge and label |
| **Pricing and availability** | | | | | |
| `price_current` | Price | Price | Price | Price | Price |
| `price_original` | If discounted | If discounted | If discounted | If discounted | Original price |
| `discount_percent` | Badge | Badge | Badge | Badge | Discount |
| `currency` | In price | In price | In price | In price | In price |
| `is_free` | Free label | Free label | Free label | Free label | Free status |
| `availability` | Badge | — | Badge | Badge | Offer availability |
| `coming_soon` | Badge | — | Badge | Badge | Release status |
| `store_url` | Store icon/link | Store icon/link | Store icon/link | Store icon/link | Store icon/link |
| **Capabilities** | | | | | |
| `single_player` | Icon | — | Icon | Icon | Icon and label |
| `multiplayer` | Icon | — | Icon | Icon | Icon and label |
| `coop` | Icon | — | Icon | Icon | Icon and label |
| `pvp` | Icon | — | Icon | Icon | Icon and label |
| `local_multiplayer` | Icon | — | Icon | Icon | Icon and label |
| `online_multiplayer` | Icon | — | Icon | Icon | Icon and label |
| `split_screen` | Icon | — | Icon | Icon | Icon and label |
| `controller_support` | Enum icon | — | Enum icon | Enum icon | Icon and label |
| **Genres, tags and categories** | | | | | |
| `boosteroid_genres` | Pills | Pills | Bounded shared preview | Bounded shared preview | Complete list |
| `steam_genres` | Pills | Deduplicated shared genre row | Bounded shared preview | Bounded shared preview | Complete list |
| `steam_tags` | Preview pills | Preview pills | Bounded shared preview | Bounded shared preview | Complete list |
| `steam_categories` | — | — | — | — | Complete list |
| `age_rating` | Badge | — | Badge | Badge | Rating |
| `content_warnings` | Abbreviated badges | Abbreviated badges | Abbreviated badges | Abbreviated badges | Categories and original wording |
| **Ratings and additional content** | | | | | |
| `metacritic_score` | Score | — | Score | Score | Score |
| `recommendations_count` | Count | — | Count | Count | Count |
| `dlc_count` | — | — | Count | Count | Count |
| **Technical metadata (internal only)** | | | | | |
| `boosteroid_id` | — | — | — | — | — |
| `steam_appid` | — | — | — | — | — |
| `boosteroid_genre_ids` | — | — | — | — | — |
| `steam_genre_ids` | — | — | — | — | — |
| `steam_category_ids` | — | — | — | — | — |
| `steam_tag_weights` | — | — | — | — | — |
| `api_status` | — | — | — | — | — |
| `collected_at` | — | — | — | — | — |

**Owner-confirmed refinements**

- Filters are collapsed by default on desktop and mobile; the user explicitly opens the panel.
- Both tables fit the available container width without horizontal scrolling. Keep genres and tags on one line: regular Table previews at most two values and Compact table at most one, with a +N link to complete details. On narrow containers, secondary columns move to the shared detail view; keep title, price, metadata and warning access visible. Do not mask an oversized table with an overflow-hidden wrapper.
- Developer is detail-only; never show it in the listings.
- Release date: display only the year in all four listings; month and year in details if the source supplies them. Do not invent a missing month or year.
- Store URL: render a small accessible external-link icon, not raw URL text, in all views. Use a validated link with `target="_blank"` and `rel="noopener noreferrer"`; omit or disable the action when no usable URL exists.
- Price is important in all four listings. Show current price with its currency, original price and discount when applicable, a distinct Free label, and an unknown-price placeholder rather than zero.
- Content warnings appear in all four listings, including both compact modes, as compact clickable warning badges that participate in the existing filter system. Show full warning wording in details. Distinguish missing metadata from an explicit absence of warnings where the source supports that distinction.
- All eight technical fields listed above are hidden everywhere, including details; preserve them internally as needed. No technical metadata section.
- The explicit fixture preview uses ten actual curated records (eight Steam and two non-Steam), including free/paid and missing-value cases. Production includes every row of both curated CSVs by membership. Do not fabricate missing prices or ratings.
- Compact table must not render inline artwork or let cover dimensions determine row height. Use a small preview icon on hover/focus and click/tap where a valid cover exists; dismiss the preview without changing row height. Regular Table retains thumbnails.
- Controller support is an enum in the curated data (e.g. full, partial, unknown), unlike the other gameplay capability booleans. Preserve the source distinction; the viewer uses green for full, blue with P for partial, grey for explicit negative states, and amber with a question mark for unknown.

The current card and table refinements supersede earlier field-level display decisions where they differ. Earlier physical iPhone acceptance and latest desktop visual acceptance are distinct validation records; current-head physical iPhone smoke, detailed timing and accessibility checks remain outstanding.

### 5.2 Approved independent review refinements

- Keep the existing dark visual identity and four views. Filters remain closed on initial load; facet groups are collapsible, searchable for larger sets, ranked by contextual frequency, and initially bounded to 12 values (selected values remain accessible). Expand to a bounded list and refine via search.
- Add inclusive minimum/maximum filters for EUR current price, release year and Metacritic score. Free games count as zero; unknown or incomparable values are excluded only when the corresponding range is active. Invalid ranges do not apply. Show removable range chips and reset all ranges with filters.
- Group content-warning source wording into a small vocabulary of text-derived categories, preserve unclassified warnings and original wording in details, and do not infer missing warnings or interpret undocumented descriptor IDs. Use readable categories in cards and short labelled badges in tables.
- Save display mode, sorting direction/key and page size in local storage when available; the viewer remains usable without storage. Provide synchronized pagination above and below results.
- Compute contextual facet counts in one pass over the catalogue, ignoring each facet's own selection and respecting other active filters. Only calculate counts for open groups when the filter panel is visible; cache the result for unchanged filter state. Precompute unique facet values once.

- Align card title, pricing and capability areas; bound card metadata and warning previews, retaining full values in details. Use storefront-specific symbols or short monograms derived from validated store-link hostnames, with a generic external-link fallback.
- Both tables preserve current-price visibility and give title more width. Regular rows may show two title lines; compact rows remain single-line. At very narrow widths, metadata previews and other secondary fields move into details rather than creating horizontal scrolling. Original price/discount may be suppressed in narrow tables, but are retained in details.
- Desktop details use a wider dialog (up to 1080px) and two-column hero/metadata layout. Cover, price, release, score, ratings, and capabilities precede long descriptions. Mobile retains a full-screen narrow layout.

## 6. Efficiency and implementation guidelines

- Use the existing Python standard-library project conventions; read semicolon-delimited UTF-8-BOM CSV via `csv.DictReader` or equivalent. Normalize data types explicitly, preserve source values, avoid merging distinct games by title.
- Embed the full catalogue once using a versioned shared-field-list and positional row payload, retaining all user-visible fields and stable Boosteroid identity. Validate Steam subset membership against the authoritative CSV pair and do not duplicate metadata. Preserve all 42 fields in the unchanged CSV outputs; omit seven unused technical fields from HTML. Report measured JSON/HTML size and build time outside the deterministic HTML.
- Keep HTML/CSS/JS as reviewable source files, bundled into one static document at generation time. No runtime framework, server, external script or font dependency is required.
- Serialize data safely for HTML embedding; handle script-closing sequences, escape untrusted descriptions and titles, validate allowed URL schemes, use DOM text APIs for text. External links must not take over the catalogue tab.
- Maintain a single typed model and central state, with precomputed normalized search text and facet values where useful. Filter/sort data before rendering; use stable tie-breakers and explicit missing-value ordering.
- Avoid eager creation of four complete layouts. Use client-side pagination, debounced search, scheduled rendering, event delegation, lazy image loading and fixed-aspect placeholders. Render only the current page; measure performance, especially on iPhone.
- Keep generation free of network collection and deterministic according to issue #4. Stage all outputs before publication; preserve previous successful files on failure.
- The current full catalogue contains 2,305 entries (1,619 Steam). Generation measured 0.2751–0.3675 seconds in recorded successful builds; HTML is 5,366,603 bytes. The owner reported fluid interactions on an older PC and confirmed physical iPhone operation. More than 3,000 entries remains a design target; the synthetic facet-count test is not a full browser benchmark. See the exact evidence in viewer build notes.

## 7. Responsive and accessibility validation

The owner accepted the earlier revised UX and full-catalogue browsing on desktop and a physical iPhone, and the latest refinements on desktop. Current-head physical iPhone smoke remains outstanding. This is manual validation, not an exhaustive browser, tablet, orientation, keyboard, contrast or assistive-technology audit. A new performance benchmark is appropriate if the catalogue grows substantially or behavior regresses. The iOS file-preview environment may differ from a browser and remote covers require connectivity.

## 8. Maintenance boundaries

- Preserve the current visual identity, four views, missing-value ordering and shared filter state. The Sort dropdown defaults to **New first**, using descending numeric Boosteroid ID as an approximation of addition order; valid saved sort preferences take precedence. Its direction is fixed; true addition timestamps are not exported. Preferences for mode, sort and page size persist when browser storage is available.
- Change `src-py/html-template/` and the Python generator, not generated HTML; use the ten-record fixture for offline tests.
- A remote-image-disabled option, offline cover bundle, further accessibility audit and GitHub Releases distribution are outside the current issue.
- Production HTML is published on catalogue-data and in Actions artifacts. The original prototype is preserved on the preview branch. See [viewer build notes](boosteroid-viewer-build.md) for generation commands, exact validation evidence and outstanding post-merge workflow checks.

The header Stores dropdown replaces the former single dataset selector. Multi-checkbox selections use OR, with distinct game counts under other filters and one visible result per group. No selection means all storefronts. Store selections combine with other filters on an individual matching entry; group icons continue showing all known storefronts.

Both table previews show up to ten highest-importance warning categories on one line, scrollable within the cell if necessary; regular cards show nine abbreviated warnings (compact four). Warning score combines distinct detected warning priorities on the matching representative, reconciling overlap with the five source-specific Steam descriptors, plus six times the explicitly supplied PEGI or required age, sortable descending by default. Missing components contribute no points but remain unknown; scores missing both components sort last. The full score and breakdown are available in details.

Warning badge styling: keep semantic hues; text-derived categories increase in chroma and brightness with their individual 0–20 importance. Steam-specific descriptors retain related hues but use stronger saturated tones and distinct icons. The same palette is applied to both table views, both card views, details and the icon guide; scoring, warning filters, ordering and preview caps are unchanged.

Final styling and validation are recorded in [viewer build notes](boosteroid-viewer-build.md#final-pr-9-validation-and-styling-baseline-2026-12-12). The latest implemented listing layout and field visibility take precedence over historical reference proposals and early validation snapshots.
