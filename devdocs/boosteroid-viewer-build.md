# Catalogue viewer UX preview sources

These assets are a mechanical extraction of the standalone [preview HTML](https://github.com/djebaz/list-boosteroid/blob/preview/issue-4-catalogue-viewer/devdocs/boosteroid-viewer-prototype.html), for issue #4 design review. They do not implement the production CSV-to-HTML pipeline.

| File | Responsibility |
| --- | --- |
| `src-py/html-template/template.html` | Document structure and three explicit insertion markers |
| `src-py/html-template/viewer.css` | Theme, responsive layout and component styling |
| `src-py/html-template/viewer.js` | Data projection, state, filtering, sorting, pagination, rendering and interactions |
| `tests/fixtures/catalogue.json` | Ten real curated records used in the preview |
| `src-py/generate_catalogue_html.py` | Offline standard-library-only bundler |

The JSON is an array of objects preserving the 42 curated CSV fields as strings (blank means unavailable), plus the boolean `steam_member` derived from the Steam-only curated output. This is the current preview's data contract, not a frozen production serialization design. No new catalogue data is fetched by the builder. Remote covers are optional at viewing time.

Run from the repository root (PowerShell, Python 3.11+):

```powershell
python .\src-py\generate_catalogue_html.py
python .\src-py\generate_catalogue_html.py --check
```

The first command generates a fixture-only standalone preview at `data/output/boosteroid-viewer-preview.html` (ignored on the implementation branch). The second verifies that output without modifying it. Do not publish this fixture-only output to the catalogue-data branch. Edit the separate source files and regenerate the local HTML for subsequent preview changes. During draft PR #5 review, run `python .\src-py\generate_catalogue_html.py --review` to generate [boosteroid-viewer-prototype.html](boosteroid-viewer-prototype.html) directly; use `--review --check` to verify it so the owner can download it directly from the implementation branch. This committed review artifact is temporary and must be removed before merging; the final production output belongs on `catalogue-data`. No runtime CSS, JS or JSON sidecar files are required when opening the generated HTML.

The split preserves the current prototype, including its existing behavior and limitations. Production integration, full-catalogue performance, and physical-device validation remain outside this mechanical extraction.

During review, change only the template, CSS, JavaScript, fixture or Python generator; regenerate the standalone preview from those sources. Never hand-edit generated HTML.

The review prototype now includes searchable bounded facets, numerical ranges, categorized warnings, optional local preferences and duplicate synchronized pagination. The fixture data remains unchanged.

The visual review refinement also aligns card sections, uses storefront-specific link symbols, improves width-constrained table priorities and widens the desktop detail dialog. Actual browser and physical-device validation remain pending.
