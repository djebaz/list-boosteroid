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

- The standalone viewer is generated from both curated CSVs, optional French Steam price history and src-py/html-template/; never hand-edit generated HTML. Keep only source and offline fixtures on code branches; write the fixed-name HTML and compact JSON to catalogue-data/data/output/. Relevant same-repository PR pushes run private enrichment (including curated output and cache persistence). Public Pages accepts only the exact validated artifact from an eligible main push, dated catalogue-data upload, or the dedicated manual price refresh on main. PR and ordinary manual previews remain private.
- Keep price scan diagnostics and change CSVs private. Only validated observations for the same Steam App ID may update EUR prices or appear in the HTML timeline. A missing quote is not a free offer; free-to-play requires exact App ID verification, separate from explicit zero-price promotions.
- Preserve the raw CSV schema and the existing curated fields; append only explicitly approved fields. Curated exports include game_group_id (43 columns); the 42-column predecessor is read-compatible. Preserve stable timestamps, time budget and cache persistence when changing either workflow. Keep enrichment and HTML-only validation separate; no network collection just to validate the viewer.
- Long descriptions use the documented versioned text-run format in the existing field; preserve legacy plain-text compatibility and plain-text search. Render only fixed catalogue-owned formatting, escape source text, and never import source HTML attributes or styles. Recover source formatting by re-enriching from cache; CSS-only refinements require only an HTML rebuild.
- The Pages publisher copies only validated production HTML to the public repository's index.html. Keep the public credential in a private Actions secret and keep Pages publication independent of collection.

- Existing `game_group_id` is the authoritative game identity for viewer metadata sharing; blank groups are singletons. Preserve the reviewed grouping rules. Do not add a separate identity/corroboration/approval gate for established group members. Resolve game membership and shared metadata references in Python; keep original storefront records, field provenance and storefront-specific filtering intact. Validate shared field applicability and Steam artwork URLs; grouping does not establish legal rights or authorize new providers. Keep private candidate/approval evidence separate from production data. Native Boosteroid artwork is excluded; do not infer addition time from createdAt or controller compatibility from native flags.
- Game-first JSON v3 is the viewer output contract; keep CSV schemas, collectors, cache and budgets unchanged. See devdocs/architecture/pipeline.md for the ownership and filtering contract. Validate this change through GitHub Actions only; distinguish offline checks from browser measurements.
