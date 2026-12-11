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
python .\src-py\generate_catalogue_html.py --review
python .\src-py\generate_catalogue_html.py --review --check
```

By default read both CSVs from `data/output/` and write
`data/output/boosteroid-catalogue.html`. Use `--input-dir` to select another
CSV directory, `--output` to select a destination, and `--metrics` to write
a separate JSON file reporting size, row counts, hash and generation duration.
Only explicit preview/review modes use the ten-record fixture. Do not publish
fixture output. The temporary review artifact in devdocs is generated only;
never hand-edit it. Remove the committed fixture HTML before final merge. The offline tests build
fixtures directly; a stale temporary review artifact cannot block full builds.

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

The owner still needs full-catalogue browser and physical iPhone validation.

Initial full-catalogue verification: [run 48862966765](https://github.com/djebaz/list-boosteroid/actions/runs/48862966765), pipeline commit `535c3d24552375f7a3464086e894cff9955dab19`, data commit `64741545fe4ef171971a664d200bcd44ce3448c3`. All 2,305 entries, 1,619 Steam entries, five offline tests passed; JSON 7,175,968 → 5,294,446 bytes (26.22% smaller); HTML 5,366,603 bytes, generation 0.2751 seconds. The second build had identical SHA-256. These are runner measurements, not browser timings.
