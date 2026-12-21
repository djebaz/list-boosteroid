# Project instructions

- Windows/PowerShell; use explicit cmdlets for filesystem work.
- Python 3.11+ standard library only. Run CLI files directly; no launchers required.
- src-py/ owns Python runtime code; src-py/html-template/ owns the catalogue viewer HTML, CSS and JavaScript source assets; src-js/ owns the Brave snippet; src-ext/ owns the Orion WebExtension.
- Keep the extension and snippet CSV contracts aligned. Scope extension permissions to Boosteroid; keep authentication in the page context. Physical iOS compatibility must be reported separately from offline checks.
- tools/ is for auxiliary tooling; tools/legacy/ is not the active pipeline.
- README is presentation and quick start; detailed material belongs in devdocs/.
- main owns the allowlisted raw input, production Steam cache, price history and generated production outputs under data/. Other local evidence and diagnostics remain ignored. PRs never change tracked raw input, production caches, price state or production outputs. Legacy data/output-test/ files may already exist; do not generate or commit new previews on a work branch.
- Source headers and generated metadata must be English; price country is FR.
- Preserve proper names and game titles; no French-header compatibility layer.
- Steam selection is case-insensitive matching of explicit launch_platforms, falling back to legacy platforms when unavailable.
- Preserve aligned name/ID and tag/weight pairs; compact | separators.
- Do not mix old French raw JSON with the marked English/France cache.
- Never store credentials or browser authentication headers in files or logs.
- Do not run network collectors simply to validate changes.
- Offline checks: python -m unittest discover -s tests -v
- Clearly distinguish offline/static checks from live browser/API validation.

- The standalone viewer is generated from both curated CSVs, optional French Steam price history and src-py/html-template/; never hand-edit generated HTML. The unified Build Boosteroid catalogue workflow runs on relevant main and PR changes, including draft PRs. A changed authoritative raw CSV on main refreshes Steam prices; other automatic catalogue builds keep existing prices. Production persists only on main/data/output/; private PR caches use one-day Actions artifacts. Trusted preview automation archives validated output on a separate private catalogue-preview/<PR> ref and updates one PR comment. It never advances the work branch. Preview outputs are never production inputs or publication sources. Public Pages receives the exact validated, persisted artifact from eligible main builds, including manual HTML-only and price refresh modes. PRs never publish.
- Keep price scan diagnostics and change CSVs private. Only validated observations for the same Steam App ID may update EUR prices or appear in the HTML timeline. A missing quote is not a free offer; free-to-play requires exact App ID verification, separate from explicit zero-price promotions.
- Generated curated CSVs use UTF-8 BOM, semicolon delimiters and LF line endings, including embedded text newlines. Git staging must preserve exact validated output bytes. Raw input readers continue accepting LF and CRLF; do not rewrite archived inputs or weaken artifact hashes.
- Preserve existing raw and curated fields; append only explicitly approved fields. Curated exports include game_group_id and owner-approved launch_platforms (44 columns); 42- and 43-column predecessors remain read-compatible. The raw CSV appends the same owner-approved launch_platforms field (17 columns); the 16-column predecessor remains read-compatible. Preserve stable timestamps, time budget and cache persistence when changing either workflow. Keep a manual HTML-only mode without Steam requests; automatic catalogue builds share the same pipeline. No network collection just to validate the viewer.
- Long descriptions use the documented versioned text-run format in the existing field; preserve legacy plain-text compatibility and plain-text search. Render only fixed catalogue-owned formatting, escape source text, and never import source HTML attributes or styles. Recover source formatting by re-enriching from cache; Manual HTML-only builds can validate CSS-only refinements; automatic relevant changes still run incremental catalogue builds.
- The Pages publisher copies only validated production HTML to the public repository's index.html. Keep the public credential in a private Actions secret and keep Pages publication independent of collection.

- Existing `game_group_id` is the authoritative game identity for viewer metadata sharing; blank groups are singletons. Preserve the reviewed grouping rules. Do not add a separate identity/corroboration/approval gate for established group members. Resolve game membership and shared metadata references in Python; keep original storefront records, field provenance and storefront-specific filtering intact. Validate shared field applicability and Steam artwork URLs; grouping does not establish legal rights or authorize new providers. Keep private candidate/approval evidence separate from production data. Native Boosteroid artwork is excluded; do not infer addition time from createdAt or controller compatibility from native flags.
- Game-first JSON v3 is the viewer output contract; keep CSV schemas, collectors, cache and budgets unchanged. See devdocs/architecture/pipeline.md for the ownership and filtering contract. Validate this change through GitHub Actions only; distinguish offline checks from browser measurements.

- Offline checks run automatically only on ready PRs (and relevant main changes); manual runs remain available. A separate trusted-base protected-path guard within the Offline checks workflow checks ready PRs. Drafts do not run the guard or Offline jobs; Preview independently refuses protected paths. Verify repository-level required-check enforcement before cutover; do not claim independent enforcement until confirmed.
