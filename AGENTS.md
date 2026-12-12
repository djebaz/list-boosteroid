# Project instructions

- Windows/PowerShell; use explicit cmdlets for filesystem work.
- Python 3.11+ standard library only. Run CLI files directly; no launchers required.
- src-py/ owns Python runtime code; src-py/html-template/ owns the catalogue viewer HTML, CSS and JavaScript source assets; src-js/ owns the Brave snippet; src-ext/ owns the Orion WebExtension.
- Keep the extension and snippet CSV contracts aligned. Scope extension permissions to Boosteroid; keep authentication in the page context. Physical iOS compatibility must be reported separately from offline checks.
- tools/ is for auxiliary tooling; tools/legacy/ is not the active pipeline.
- README is presentation and quick start; detailed material belongs in devdocs/.
- data/ contains ignored local inputs, caches, audit evidence and outputs.
- Source headers and generated metadata must be English; price country is FR.
- Preserve proper names and game titles; no French-header compatibility layer.
- Steam selection is case-insensitive platform substring matching.
- Preserve aligned name/ID and tag/weight pairs; compact | separators.
- Do not mix old French raw JSON with the marked English/France cache.
- Never store credentials or browser authentication headers in files or logs.
- Do not run network collectors simply to validate changes.
- Offline checks: python -m unittest discover -s tests -v
- Clearly distinguish offline/static checks from live browser/API validation.

- The standalone viewer is generated from both curated CSVs and src-py/html-template/; never hand-edit generated HTML. Keep only source and offline fixtures on code branches; publish the fixed-name production HTML and compact JSON on catalogue-data/data/output/.
- Preserve the raw CSV schema and the existing curated fields; append only explicitly approved fields. Curated exports include game_group_id (43 columns); the 42-column predecessor is read-compatible. Preserve stable timestamps, time budget and cache persistence when changing either workflow. Keep enrichment and HTML-only validation separate; no network collection just to validate the viewer.
- The Pages publisher copies only validated production HTML to the public repository's index.html. Keep the public credential in a private Actions secret and keep Pages publication independent of collection.

- Display grouping is not permission or sufficient identity evidence for cross-store metadata reuse. Keep private candidate/approval evidence separate from production data. Native Boosteroid artwork is excluded; do not infer addition time from createdAt or controller compatibility from native flags. New provider or sibling reuse requires explicit field-level verification, permission and provenance.
