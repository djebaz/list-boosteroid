# Native discovery and cross-store cache reuse (issue #8, phases 1–2)

PR #9 completes native field discovery, offline matching/review infrastructure, generic display grouping and the viewer refinements. It deliberately enables no new public metadata or artwork reuse. The raw 16-column source remains unchanged; the approved curated 43-column and compact JSON v2 contracts add only the group identifier. Legacy 42-column snapshots remain readable. Production Steam sibling reuse belongs to a separate PR under issue #8. The review procedures below describe historical PR #9 discovery and private diagnostics; the current production identity decision is defined in [the game-first architecture](../architecture/pipeline.md#game-first-catalogue-model-approved-direction-issue-8).

## Native discovery

Use the updated Brave snippet in a signed-in catalogue tab. Change a catalogue filter without reloading and run `await inspectBoosteroidFields()` instead of the full CSV export. In Orion use **Inspect fields**, change a filter, then **Save inventory**. The mode requests only the first page (at most 50 records) of each existing collection, not the genres or entire catalogue. It reports allowlisted top-level metadata field names and counts by JSON type only. No raw values, URL, credentials or arbitrary object keys are included. Normal CSV export is unchanged; no new permissions.

### Completed owner investigation — 2026-12-12

The owner ran the inventory on a physical iPhone using Orion. The supplied version-1 sanitized inventory covers the first 50 records of Catalogue and Install (100 total); the following transcription contains only field names, types and counts, not raw values or URLs.

| Field | Catalogue (50) | Install (50) |
| --- | --- | --- |
| controller | 50 boolean | 50 boolean |
| createdAt | 50 number | 50 number |
| descriptionUrl | 1 string, 49 null | 47 string, 3 null |
| developer | 49 string, 1 null | 48 string, 2 null |
| genre | 50 array | 50 array |
| id | 50 number | 50 number |
| maintenance | 50 boolean | 50 boolean |
| monetizeType | 50 string | 50 string |
| name | 50 string | 50 string |
| platform | 50 array | 50 array |
| publisher | 50 string | 50 string |
| stores | 50 object | 50 object |
| unavailable | 50 boolean | 50 boolean |

Owner decision after physical investigation: the only potentially useful additions were createdAt and native cover artwork. Native artwork is excluded: the owner reports that reuse rights are unavailable. The artwork finding comes from the owner's inspection, not from the sanitized field inventory. The inventory does not establish timestamp semantics, controller meaning, nested fields, or image availability/rights. No new controller inference is permitted. createdAt is deferred; do not treat it as confirmed addition time or change the ID-based New first sort. descriptionUrl and other native fields will not be pursued for additional enrichment in this scope. No native artwork/description collection, storage, public reuse, schema extension or additional permission is approved.

Native discovery is complete by explicit exclusion of unsupported/unapproved sources, not a claim that every possible field or semantic has been exhaustively verified. Brave inventory parity is covered offline; a separate physical Brave discovery run is not evidenced and is not required for the owner's decision to stop native research. Do not commit raw response objects, credentials, headers, signed URLs or private review artifacts.

## Offline cache sibling audit

Use the raw CSV corresponding to the existing curated pair (see run-provenance.json). Run from the repository root:

```powershell
python src-py/audit_cross_store_matches.py --source data/input/boosteroid-catalogue.csv --curated-dir data/output --report-dir data/audits/cross-store
```

The report directory must not already exist. The tool reads the source and both curated files, validates ID/title/collection alignment and exact Steam subset, and indexes Steam siblings by exact case-insensitive title after removing only a known trailing storefront suffix. No requests are issued; the curated Steam rows already contain cache-derived metadata. Candidates are not confirmed matches.

Only a single candidate with matching nonempty developer or publisher, no conflicting nonempty companies, a verified source App ID, successful cached base-game metadata, no variant tokens and usable fields is marked reviewable. Multiple candidates, conflicting companies, editions, demos/betas and missing evidence are reported, not automatically joined. Conservative rules intentionally miss some valid matches. Manual resolutions for ambiguous cases are deferred until the report is reviewed.

The review file is private, versioned JSON with `version: 1`, `approved: []`, `denied: []`. For each approved record, copy the target_id, donor_id and fingerprint from the audit, supply a list of explicitly permitted fields (short_description, long_description, cover_image), and document identity evidence and permission. IDs are strings. A fingerprint binds the approval to the current source identity; review again after changes. Example (placeholder values, not an actual approval):

```json
{"version":1,"approved":[{"target_id":"1","donor_id":"2","fingerprint":"COPY_FROM_REPORT","fields":["short_description"],"evidence":"Verified same game and edition using publisher evidence","permission":"Record applicable private reuse permission"}],"denied":[]}
```

Then run the same command with a new --report-dir and --review path. It writes a private cross-store-preview.csv (not a canonical production filename) and a per-field audit. It copies only explicitly approved nonempty values into missing fields; Steam rows, membership, store links, prices, controller flags, Steam-specific fields, timestamps and all other fields are unchanged. Cover URLs must be HTTPS, recognized Steam CDN hosts, exact donor App ID, header path and optional numeric cache-buster only. No images are downloaded. The author cannot verify legal permission from a free-text note; reviewer approval is a gate, not a rights determination. Do not publish the preview or audit evidence.

## Validation and next decisions

- Offline tests cover matching, ambiguity, variant rejection, stale/denied approvals, invalid cache identity and image URLs, and storefront invariants. JS fixture tests check inventory parity and absence of raw data. Physical Orion inventory was owner-validated; physical Brave inventory was not independently evidenced.
- Real-snapshot candidate reviews informed the generic grouping rules (see expanded discovery below). Issue #8's 377 normalized-title candidates are a baseline, not a confirmed match count. Further permission-gated, field-level verification is needed before production reuse.
- Historical PR #9 decision: production Steam sibling reuse was deferred. Superseding owner decision for issue #8: existing production group IDs establish game identity without additional company or raw-source corroboration or per-pair approval. Field validity, applicable reuse rights, source provenance and storefront scope remain separate concerns. Private review candidates are not production inputs. IGDB, SteamGridDB, RAWG and broader artwork fallbacks remain separate follow-ups.


## Expanded discovery (multi-store groups and first significant word)

Run the separate offline discovery stage with the original review CSV, including owner decisions:

```powershell
python src-py/discover_cross_store_groups.py --source data/input/boosteroid-catalogue.csv --curated-dir data/output --previous-review data/audits/cross-store/reviewed.csv --report-dir data/audits/cross-store-expanded
```

The previous review is optional. This creates a private expanded-review.csv and groups.json. It normalizes trademark symbols, punctuation and recognized storefront suffixes, retaining edition words and numbers. Proposed groups can have any number of members, including multiple Steam donors and groups without a Steam donor. For targets with no exact or retained previous candidate, first significant word (ignoring leading articles) generates all matching Steam candidates; title similarity and company corroboration rank them without auto-approval. A candidate is one target/donor pair; explicit decisions transfer only for the same IDs and fingerprint. A stale decision fails the run rather than disappearing silently.

Confirmed groups are connected components of explicitly accepted pairs; conflicting negative decisions or multiple App IDs are flagged for resolution. First-word diagnostic candidates alone are not verified identities; they are distinct from the authoritative production groups. No enrichment is enabled, and artwork is excluded from new reuse proposals pending permission. The old audit and private preview remain separate; this report is not an approval file for that tool. Do not copy metadata solely on the basis of first-word matches or transitive membership.

Full-catalogue exploratory review snapshot (run 48877220609): 686 targets, 378 existing pairs, 16 new normalized-exact pairs, 478 first-word pairs, 163 unmatched rows, 1,035 total review rows; 77 existing positive owner decisions. These counts describe the local experiment and are not an automatic accuracy claim. Raw review decisions and generated review HTML/CSV are private artifacts, not committed to code branches.

### Numeric conflict guard and close-unmatched review

Explicit conflicting title years (1900–2099) or aligned standalone Arabic/Roman sequel numerals (Roman I–XXXIX) are automatic unmatches. Equivalent Roman and Arabic numbers agree. Missing or unequal-length numeric sequences are not inferred to conflict; no other normalization or edition rules change. Rejected pairs remain in the audit with `audit_status=numeric_conflict`; the effective decision is different_game even if an earlier manual positive exists, while original manual fields are retained for audit. Such edges cannot create confirmed groups. The private review UI may filter to undecided candidates for targets without an effective confirmed match, sorted by title similarity, excluding automatic unmatches. Similarity is not proof of identity.

## Consolidated identity rules and output contract

The shared `src-py/game_identity.py` module is the only title identity normalizer. Production grouping is derived from current catalogue titles, without importing review CSVs or hardcoding any owner decision, title or ID. It strips recognized storefront suffixes and trademark/punctuation differences, normalizes case and standalone Roman/Arabic numerals, retains edition words, rejects conflicting title years/numbers and edition markers, and uses exact canonical title equality. Broad first-word similarity is diagnostic only. Distinct known Steam App IDs in an otherwise identical title bucket prevent automatic grouping; missing IDs alone do not. Existing explicit review decisions are optional historical evidence in the private diagnostic, never production inputs.

The 16-column source stays unchanged. Both curated CSVs append a single `game_group_id` field (43 columns). Nonempty IDs are deterministic 20-character SHA-256 prefixes of the canonical title, shared by every member of a multi-entry group; singletons and ambiguous App-ID groups are blank. IDs do not depend on member order, number of stores or manual review. Every store keeps its own Boosteroid row, link, price, availability, Steam membership and metadata. No metadata or images are copied. The full catalogue is authoritative; the Steam-only CSV keeps the same key even when other members are outside the subset. The previous 42-column CSVs remain readable; HTML-only generation derives groups from that snapshot until the next enrichment emits the new column. No raw-data re-collection is necessary for the migration.

Compact viewer JSON schema version 2 appends the same string key to each positional row, stored once per row with no repeated lists. The standalone boosteroid-catalogue.json is byte-identical to the embedded JSON payload. HTML collapses matching rows into one result per group and exposes all known storefront entries in the shared detail view, with navigation and existing store links. Both files are generated from the same snapshot; private data-branch workflows publish them together, while Pages still publishes HTML only. No rights or metadata-reuse policy is changed. The previous audit's explicit field-permission preview remains separate from automatic identity grouping.

The viewer now collapses matching rows into a single game result in every view; the underlying CSV/JSON rows and group identifiers are unchanged. See the [viewer build guide](../boosteroid-viewer-build.md#one-result-per-game-grouped-viewer) for representative, filter, price, sorting and storefront link behavior.
