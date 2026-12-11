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
never hand-edit it. Remove it and its consistency test before final merge or
adjust the test to check a temporary generated fixture instead.

The **Generate Boosteroid HTML catalogue** workflow builds the full catalogue
on changes to viewer sources or its workflow, or manual dispatch once it is
present on the default branch. It reads a pinned checkout of the latest
published CSV pair from catalogue-data, verifies reproducibility, and uploads
HTML plus metrics as an artifact. It does not collect metadata or mutate
catalogue-data. The existing enrichment workflow also generates HTML before
publication, in the same budget and atomic output commit as its CSV pair.
Changes directly to the curated data branch require the HTML workflow definition
on that branch (GitHub push events use the receiving branch's workflow).
Commits made with GITHUB_TOKEN do not recursively start push workflows; the
existing enrichment workflow generates HTML inline for that reason.

The owner still needs full-catalogue browser and physical iPhone validation.
