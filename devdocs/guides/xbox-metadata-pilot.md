# Private Xbox PC metadata pilot

This is the first slice of issue #60, not a second price POC or a production rollout. Use both curated CSVs from the same existing catalogue build and its verified Xbox price state.

```powershell
python tools/xbox_metadata_pilot.py --limit 20 --fetch
```

Open `tmp/xbox-metadata-pilot/preview.html`; `report.json` reports existing, gained, and missing fields plus unmapped genres and PEGI descriptors. To repeat from the local cache without calling Microsoft, omit `--fetch`. Use `--input-dir` and `--price-state` if working with a different validated snapshot. Keep the report, normalized English cache, and rendered HTML private. Nothing from this command belongs in a commit.

The bounded sample skips titles with a grouped Steam sibling and uses only verified Xbox PC purchase IDs. The English product title must match the game or its existing Standard/Preview identity. Non-English or unconfirmed rows remain unchanged. The shared Genres filter uses exact documented mappings only. The existing viewer computes a private score using the strongest warning per family and a single age contribution; the public score stays unchanged.

Microsoft release dates and explicit PC capabilities are reported for audit but do not change the viewer. Validate taxonomy coverage, comparative warning scores, indicative release dates, capability semantics, desktop/iPhone appearance and permitted reuse before broadening the sample or enabling any publication. The pilot has no workflow changes and the publisher rejects its preview payload.
