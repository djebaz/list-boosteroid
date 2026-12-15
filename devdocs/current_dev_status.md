# Current development status

## 2026-10-08 project organization

- Code separated into src-js/ and src-py/, no launcher wrappers.
- Auxiliary historical tags script retained in tools/legacy/; not active pipeline.
- English source CSV, English/France appdetails cache, tags cache, audit evidence
  and latest curated outputs copied from Downloads. Originals remain intact.
- Inputs/outputs/cache are local and Git-ignored; the owner initialized Git. No
  commits, remote configuration or publication were performed by the assistant.
- Project-relative defaults work independently of PowerShell's current directory.
- Python collector, curator and optional auditor expose their existing CLIs directly.
- Optional auditor now has -i/-o arguments and a guarded main entry point.

## Validation boundary

Offline smoke tests cover syntax, CLI help, English source headers, substring Steam
selection, plan-only no-write behavior, and generation of both curated exports.
Full local collector plan and curator dry-run also validate the imported snapshot.
No live API request or live browser export is part of the reorganization checks.
The reconstructed JS scraper was previously syntax/mock checked, not freshly run
end-to-end during this reorganization. Imported data is a snapshot, not current availability.

## Orion WebExtension proof of concept

- Added a separate src-ext/ package adapted from the existing browser exporter.
- Page-context collection, progress, cancellation and a separate user-initiated CSV save.
- Physical Orion installation, live authentication, catalogue retrieval and iOS download remain unvalidated. Python pipeline and Brave snippet unchanged.


## 2026-12-11 catalogue viewer (issue #4)

- Production generator and source assets are implemented; both curated CSVs remain authoritative.
- Enrichment runs #17 and #18 at `ef0fba7deead11ab1d2a0450632f48a59eb24ded` succeeded. First publication added HTML; repeat changed only provenance. Owner confirmed fluid full-catalogue desktop operation and physical iPhone usability.
- Fixture HTML is not tracked on the implementation branch. Source assets and offline fixtures remain tracked; the historical prototype remains on the preview branch.
- [Validation evidence and remaining workflow checks](boosteroid-viewer-build.md#full-catalogue-validation-11-december-2026). Standalone production publication and manual dispatch require main registration; failure-path integration is source-reviewed.

## 2026-12-12 game-first viewer (issue #8)

- Owner approved the reviewed production grouping as the authoritative game identity; no additional company, raw-source or per-pair identity gate for existing groups.
- Approved direction: Python-resolved game membership and metadata references, compact JSON v3, game-first filtering and unchanged storefront entries and CSV contracts. See [pipeline architecture](architecture/pipeline.md#game-first-catalogue-model-approved-direction-issue-8).
- Runtime v3 encoder, game-first viewer, shared field sources, metrics and publication validator implemented on PR #10. Validation is through existing GitHub Actions only; no local tests or new test cases. Browser performance and physical-device behavior remain unmeasured.

## 2026-12-12 description formatting (PR #11)

- Cached Steam long descriptions retain paragraphs, line breaks, list markers, two heading levels and bold/italic emphasis in the existing string field; legacy plain text and plain-text search remain compatible. The viewer omits raw Steam content descriptor IDs from warning prose without changing classification, and long descriptions use the full detail width.
- The owner accepted the final muted-blue heading and inline strong styling at runtime commit `9d6aaa70c09734c310e3089772761f22d24f38a1`. [GitHub Actions offline checks](https://github.com/djebaz/list-boosteroid/actions/runs/48925372659) passed for that commit. Owner visual feedback is targeted; no new exhaustive desktop/mobile or public-publication validation is claimed.
- Re-enrich legacy descriptions from cache to recover formatting; rebuild HTML only for subsequent CSS changes. See the [viewer formatting and validation notes](boosteroid-viewer-build.md#readable-long-descriptions-pr-11) for the exact rendering contract and evidence.

## Catalogue workflow rationalization (issue #37 / PR #38)

The target implementation consolidates the build into three manual modes, adds draft-aware offline checks and trusted-base protected-path status, isolates PR cache state in one-day artifacts, commits private test outputs to each originating PR branch (owner clarification; test files may merge normally), and verifies persisted production provenance before independent public publication. The scheduled price refresh is Monday and Thursday at 21:00 Europe/Paris. Cutover is deliberately manual: transfer the raw input, reviewed caches and price history once, regenerate production output, and retain the old catalogue-data branch until verification. No migration helper is required. GitHub ruleset access reported an upgrade requirement and branch-protection access was denied; independent required-check enforcement remains a rollout blocker. New production and PR-branch output persistence must be validated in Actions after registration and data transfer. Do not treat source review or historical runs as proof of the new pipeline.
