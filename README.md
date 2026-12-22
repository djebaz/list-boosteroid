# list-boosteroid

A pipeline to export Boosteroid games and build curated CSVs and a searchable,
standalone HTML catalogue with English Steam descriptions, classification,
community tags and French prices.

## Features

- Full Catalogue + Install export from a logged-in Brave tab.
- Resumable Steam metadata and batched user-tag collection.
- Two curated CSVs: all platforms and Steam only, with 44 fields each, including a shared game group identifier.
- Standalone responsive HTML catalogue with five views, search, filters and readable formatted game descriptions. The [Prices view](devdocs/boosteroid-viewer-build.md#prices-view-and-history) compares recent Steam and Xbox PC prices in France; game details show the full saved history, even with one storefront selected.
- Compact multi-value lists, aligned tag weights, and availability reasons.
- Python standard library only; no Node.js runtime or API key required.

## Quick start

Python 3.11+ and Brave are required. Run from PowerShell:

```powershell
Set-Location 'C:\Users\dje\Documents\GitHub\list-boosteroid'
python .\src-py\fetch_steam_appdetails.py --plan
python .\src-py\enrich_boosteroid_csv.py -a .\data\audits\steam-availability\steam-availability-43.csv -f --force
```

The second command writes both curated CSVs. It reuses cached metadata and tags;
`-f` can make network requests for missing tags. Use `--dry-run` for offline validation.

Generate the standalone viewer and its compact JSON from the existing curated CSVs (offline):

```powershell
python .\src-py\generate_catalogue_html.py
```

Open `data/output/boosteroid-catalogue.html` locally or browse the [public catalogue](https://djebaz.github.io/boosteroid-catalogue/). Select `html_only` in **Build Boosteroid catalogue** to rebuild without contacting Steam. See the [viewer build and Pages publishing guide](devdocs/boosteroid-viewer-build.md) for private workflow outputs and publication.

For a fresh catalogue, run `src-js/export_boosteroid_catalogue.js` as a Brave
DevTools snippet, not with Node. Save its export as `data/input/boosteroid-catalogue.csv` and commit the replacement directly to `main` (not a PR). The relevant push automatically builds and, after validation and persistence, publishes the catalogue. For PR previews, use the **Catalogue preview** comment on the PR for the latest private HTML download.

## Project layout

```text
src-js/              Browser catalogue exporter
src-ext/             Orion WebExtension (iOS proof of concept)
src-py/              Python collectors, curator, HTML generator and availability audit
src-py/html-template/ Viewer HTML, CSS and JavaScript sources
tools/legacy/        Original standalone tags tool (superseded)
tests/               Offline smoke tests
devdocs/
   guides/            Commands, workflow and script details
   architecture/      Data flow and format contracts
   current_dev_status.md
data/input/          Fixed-name raw CSV (main only)
data/cache/          Allowlisted production Steam cache (main only)
data/steam-price-watch/ Private price history and reports
data/output/         Generated production CSVs, HTML, JSON and provenance
data/output-test/    Legacy snapshots only; current previews are private Actions artifacts
data/audits/         Local evidence (ignored)
```

No redundant launchers: run the Python CLI files directly from `src-py/`.
Existing Downloads data was copied, not moved. The English/France cache is retained;
old French caches and partial exports are excluded.

## Documentation

- [Workflow and commands](devdocs/guides/workflow.md)
- [GitHub Actions catalogue enrichment](devdocs/guides/github_actions_enrichment.md)
- [HTML catalogue generation and publication](devdocs/boosteroid-viewer-build.md)
- [Browser export](devdocs/guides/export_boosteroid_catalogue.md)
- [Orion extension: package, install and export](devdocs/guides/orion_extension.md)
- [Steam collector](devdocs/guides/fetch_steam_appdetails.md)
- [Curated CSV export](devdocs/guides/enrich_boosteroid_csv.md)
- [Architecture](devdocs/architecture/pipeline.md)
- [Validation and current status](devdocs/current_dev_status.md)

## Checks

```powershell
python -m unittest discover -s tests -v
```

Checks are offline. Live collection is deliberately separate from validation.
