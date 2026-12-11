# Catalogue HTML generation

The authoritative data is the two unchanged curated CSVs (42 columns each).
The generator reads the complete full catalogue and validates Steam subset rows by
Boosteroid ID and exact CSV values. It embeds each game once. The version-1 JSON
payload contains one shared field array, positional records and a preview flag.
The viewer retains all user-visible fields plus Boosteroid identity and Steam
membership; the seven unused technical fields remain in the CSVs. Descriptions
and source strings are preserved. No network calls, cover downloads, external
runtime scripts or third-party Python packages are needed.

Run from the repository root (PowerShell, Python 3.11+):

```powershell
python .\src-py\generate_catalogue_html.py
python .\src-py\generate_catalogue_html.py --check
python .\src-py\generate_catalogue_html.py --preview
python .\src-py\generate_catalogue_html.py --preview --check
```

By default read both CSVs from `data/output/` and write
`data/output/boosteroid-catalogue.html`. Use `--input-dir` to select another
CSV directory, `--output` to select a destination, and `--metrics` to write
a separate JSON file reporting size, row counts, hash and generation duration.
Only explicit `--preview` uses the ten-record fixture; it writes the ignored
`data/output/boosteroid-viewer-preview.html` by default. Do not publish fixture
output or manually edit any generated HTML. The temporary committed prototype
has been removed from the implementation branch. The historical prototype is
preserved on `preview/issue-4-catalogue-viewer`. Offline tests build fixtures
directly without relying on a committed HTML artifact.

The **Generate Boosteroid HTML catalogue** workflow builds the full catalogue
on changes to viewer sources or its workflow, or manual dispatch once it is
present on the default branch. It reads a pinned checkout of the latest
published CSV pair from catalogue-data, verifies reproducibility, and uploads
HTML plus metrics as an artifact. It does not collect metadata. A separate
publication job with contents-write permission runs only for main or
catalogue-data builds using main's viewer code. It verifies the artifact hash,
requires the exact source data and pipeline revisions to still be current,
and commits only the fixed-name `data/output/boosteroid-catalogue.html` to
catalogue-data via a normal fast-forward push. If bytes are unchanged, no
commit is made. Feature branches and the pre-merge fallback are artifact-only.
No ZIP or build metrics are committed. The existing enrichment workflow also
builds and verifies HTML inline after successful curation, within the same time
budget, before publishing both CSVs, HTML and provenance in a single output
commit. The existing ZIP includes all four files. A generation failure or
budget exhaustion prevents output publication; completed cache entries can
still be persisted.
The same workflow definition is installed on catalogue-data to trigger on direct
changes to either curated CSV. It checks out main for viewer code (the trusted
implementation branch is a temporary fallback until main contains the generator).
Raw dated exports and cache-only commits do not trigger HTML generation because
the HTML's inputs are the curated CSV pair, not raw exports. A mismatched CSV
pair fails validation instead of publishing inconsistent data.
Commits made with GITHUB_TOKEN do not recursively start push workflows;
enrichment generates HTML inline for that reason. No additional dispatch is
needed. Concurrent non-fast-forward pushes are rejected rather than forced.

## Full-catalogue validation (11 December 2026)

- **Tested pipeline commit:** `ef0fba7deead11ab1d2a0450632f48a59eb24ded` (runs #17 and #18; preserve this exact reference).
- **Automated generator validation:** [standalone run 48862966765](https://github.com/djebaz/list-boosteroid/actions/runs/48862966765) and [run 48863336405](https://github.com/djebaz/list-boosteroid/actions/runs/48863336405) passed the five offline generator tests and repeated full builds with identical hashes. The 2,305-entry catalogue includes 1,619 Steam entries. The compact JSON reduced the uncompressed payload from 7,175,968 to 5,294,446 bytes (26.22%); HTML is 5,366,603 bytes. The first generation took 0.2751 seconds on the runner.
- **Enrichment integration:** [run #17](https://github.com/djebaz/list-boosteroid/actions/runs/48865439507) succeeded in 23 seconds; HTML generation took 0.3675 seconds. Data commit `debdceb51548ef83dc223ef98b3d3b2f3feb6ff6` added the HTML and updated provenance without changing either CSV or the cache. The existing ZIP uploaded successfully.
- **Deterministic repeat:** [run #18](https://github.com/djebaz/list-boosteroid/actions/runs/48866379208) succeeded in 21 seconds; generation took 0.3352 seconds. Data commit `60f49b688953c9b03325739e656371416b859792` changed only `run-provenance.json` (two additions, two deletions). All 3,213 cache files were validated and zero were added. Both runs generated and independently checked the same SHA-256: `48ec99722b1b1a9cbbe719f499b8451bbf75b19f34557ef4bf3fa378140e35eb`.
- **Owner validation, not automated:** the owner reported fluid search, filters and browsing with no noticeable latency on an older PC, and confirmed the full HTML catalogue works well on a physical iPhone. The owner accepted the revised UX. No formal per-interaction timing, device matrix or accessibility audit was performed.
- **Remaining verification:** standalone manual dispatch and production publication/no-op/stale-revision guards require main registration; feature-branch build and pre-merge data-branch fallback were exercised and correctly skipped publication ([PR run](https://github.com/djebaz/list-boosteroid/actions/runs/48864119583), [data run](https://github.com/djebaz/list-boosteroid/actions/runs/48864141341)). A direct curated-CSV-change trigger has not been separately exercised. Failure/timeout protection is source-reviewed, not re-tested by deliberate failure. The synthetic 3,000-record facet logic test is not a real 3,000-entry browser benchmark.
