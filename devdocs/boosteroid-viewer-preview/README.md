# Catalogue viewer UX preview sources

These assets are a mechanical extraction of the standalone [preview HTML](../boosteroid-viewer-prototype.html), for issue #4 design review. They do not implement the production CSV-to-HTML pipeline.

| File | Responsibility |
| --- | --- |
| `template.html` | Document structure and three explicit insertion markers |
| `viewer.css` | Theme, responsive layout and component styling |
| `viewer.js` | Data projection, state, filtering, sorting, pagination, rendering and interactions |
| `catalogue.json` | Ten real curated records used in the preview |
| `build_preview.py` | Offline standard-library-only bundler |

The JSON is an array of objects preserving the 42 curated CSV fields as strings (blank means unavailable), plus the boolean `steam_member` derived from the Steam-only curated output. This is the current preview's data contract, not a frozen production serialization design. No new catalogue data is fetched by the builder. Remote covers are optional at viewing time.

Run from the repository root (PowerShell, Python 3.11+):

```powershell
python .\devdocs\boosteroid-viewer-preview\build_preview.py --check
python .\devdocs\boosteroid-viewer-preview\build_preview.py
```

The first command checks the committed standalone HTML without modifying it. The second assembles the same output path. Edit the separate source files and regenerate the HTML together for subsequent preview changes. No runtime CSS, JS or JSON sidecar files are required when opening the generated HTML.

The split preserves the current prototype, including its existing behavior and limitations. Production integration, full-catalogue performance, and physical-device validation remain outside this mechanical extraction.
