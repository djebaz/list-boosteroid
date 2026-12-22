# Private Xbox PC metadata pilot

This is the first slice of issue #60, not a second price POC or a production rollout. Use both curated CSVs from the same existing catalogue build and its verified Xbox price state.

```powershell
python tools/xbox_metadata_pilot.py --limit 20 --fetch
```

Open `tmp/xbox-metadata-pilot/preview.html`; `report.json` reports existing, gained, and missing fields plus unmapped genres and PEGI descriptors. To repeat from the local cache without calling Microsoft, omit `--fetch`. Use `--input-dir` and `--price-state` if working with a different validated snapshot. Keep the report, normalized English cache, and rendered HTML private. Nothing from this command belongs in a commit.

The default cohort samples Xbox PC entries without a grouped Steam sibling that still lack at least one display field. To compare matched Steam/Xbox entries in a separate preview, use `--cohort matched --output-dir tmp/xbox-metadata-matched`. The matched preview includes the Steam siblings so it exercises the existing fallback. The report counts a field already supplied by either catalogue entry as covered; additional warning evidence can change a score without increasing coverage. Both cohorts use only verified Xbox PC purchase IDs; the English metadata title must match the game or its existing Standard/Preview identity. The revised normalization uses `cache-v2.json`; the old cache is not read or overwritten.

The shared Genres filter uses exact mappings only. Search includes displayed Microsoft descriptions, developer/publisher and genres. Existing metadata, including Steam fallback, takes precedence. The original scoring weights and formula remain in use. Equivalent Xbox and existing warning evidence is counted once; a stronger Xbox violence label replaces the basic one for the same signal, while distinct labels such as gore still contribute separately. Strong PEGI violence uses the higher existing violence tier; language has only one existing weight. The private audit retains all PEGI descriptor codes. Steam and verified Xbox entries in the same catalogue game group share the warning labels and one age component. A valid existing age wins (Steam first); Microsoft PEGI fills an unavailable age, never adds a second one. Editions in separate groups do not share ratings. The private pilot detail view shows the prior score for comparison. Steam entries without new Xbox evidence keep their prior score.

Microsoft release dates and explicit PC capabilities are reported for audit but do not change the viewer. Validate taxonomy coverage, comparative warning scores, indicative release dates, capability semantics, desktop/iPhone appearance and permitted reuse before broadening the sample or enabling any publication. The pilot has no workflow changes and the publisher rejects its preview payload.

## Catalogue integration

The normal catalogue workflow now runs the same Xbox normalization after curation and price handling, on both same-repository PR previews and main. It reuses the saved verified Xbox PC purchase IDs, never a new title search, and keeps FR/en-US metadata in `data/cache/xbox-metadata/state.json`. This cache is separate from Steam and from prices. Refreshes request at most twenty IDs per batch and use four workers. Fresh entries are reused; old usable values survive request errors, and omitted fields are retained for the same verified product and title identity. The replacement is validated and atomically written only within the cache size bound. HTML-only builds read the pinned cache and never contact Microsoft. If no valid cache is available, the catalogue renders without the Xbox metadata overlay; Xbox price history is independent.

The output includes only approved viewer fields with an Xbox product ID verified in the price block. The publisher validates that binding, the field schema and URLs, and rejects private pilot HTML as before. No raw provider response, timestamps from the metadata cache or private audit fields are published. The existing main-only publisher remains the boundary: a PR build exercises the normal path without deploying.

The current release-date and capability observations remain audit-only until verified for the PC edition and the Boosteroid experience. Before merging, review public reuse and retention, compare the catalogue preview with the prior site, and check a physical iPhone separately from Chromium.
