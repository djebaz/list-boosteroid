# Native discovery and cross-store cache reuse (issue #8, phases 1–2)

This PR deliberately does not enable new public metadata. No changes to the 16-column source or 42-column curated schemas, HTML payload, production enrichment or Pages publication.

## Native discovery

Use the updated Brave snippet in a signed-in catalogue tab. Change a catalogue filter without reloading and run `await inspectBoosteroidFields()` instead of the full CSV export. In Orion use **Inspect fields**, change a filter, then **Save inventory**. The mode requests only the first page (at most 50 records) of each existing collection, not the genres or entire catalogue. It reports allowlisted top-level metadata field names and counts by JSON type only. No raw values, URL, credentials or arbitrary object keys are included. Normal CSV export is unchanged; no new permissions.

This sample may miss older records and fields nested in objects. Locally inspect a few representative application responses in the browser's Network response panel, including storefronts absent from the sample. Do not copy headers or full response objects into GitHub. Record only reviewed, sanitized field/type examples, controller meaning, timestamp semantics and permitted image host/path patterns; verify actual image dimensions, stability, credential-free access and permissions before any integration. A name/type alone is not proof of semantics or rights. No live inspection has been performed by the author.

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

- Offline tests cover matching, ambiguity, variant rejection, stale/denied approvals, invalid cache identity and image URLs, and storefront invariants. JS fixture tests check inventory parity and absence of raw data; physical Brave/Orion validation is still required.
- Run the audit on the current matched snapshot and review a representative sample of both reviewable and rejected entries. Issue #8's 377 normalized-title candidates are a baseline, not a confirmed match count.
- Approve public content/rights and source labels before enabling cache reuse in the production curator; actual native fields and controller semantics remain open until the logged-in test. No IGDB, SteamGridDB, RAWG, schema changes or public deployment changes in this PR.
