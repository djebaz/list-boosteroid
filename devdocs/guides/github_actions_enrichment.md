# GitHub Actions catalogue enrichment

The `catalogue-data` branch stores dated raw catalogue snapshots and the
reusable Steam cache. Upload the unmodified Orion CSV to `data/`, retaining
the `boosteroid-catalogue-YYYY-MM-DD.csv` filename. The workflow selects the
latest valid filename date. Replace the same file for another export on the
same day. Do not merge the data branch into main.

The **Enrich Boosteroid catalogue** workflow is manual-only. Uploads, pushes,
pull requests and cache commits do not start enrichment. Once merged into
main, use Actions > Run workflow and choose the maximum job duration:
3, 5 (default), 10, 15 or 30 minutes. The job uses a standard Linux runner.
The collection/curation subprocess stops before the hard job timeout,
reserving 90 seconds for cache persistence, output publication and artifact upload. A budget
exhaustion fails the run rather than publishing incomplete CSVs. Dispatch
again to resume from committed entries. Hard cancellation, insufficient time
to push, or runner failure can still prevent persistence.

The job checks out the Python pipeline at the dispatched commit (main by
default, or a trusted feature branch selected for testing) and the latest data
branch snapshot. It validates the source CSV and copies it byte-for-byte to
the normal local input path. It validates both locale markers and reusable
JSON entries before seeding the workspace:

- `data/cache/steam-appdetails/cache-locale.json` and `raw/<appid>.json`
- `data/cache/steam-tags/context.json`, `tag_names.json`, and `<appid>.json`

Both marked cache directories must exist. English metadata and French pricing
are required. Only missing entries are fetched; appdetails uses 30 requests
per minute, and the curator fetches missing tags in batches. Existing cached
prices are not refreshed. No historical availability audit or App ID map is
supplied. Missing verified IDs remain in the output; collector request
failures stop export.

On success or ordinary collection failure, the job attempts to append
validated new cache JSON files to catalogue-data using the built-in
GITHUB_TOKEN with contents write permission. Existing entries are not
overwritten or deleted. No commit is made if nothing is new. A non-fast-forward
push or branch protection rejects the save; no force push is used. Avoid
editing the data branch while a job is running, and pull before the next local
upload. No Actions cache or personal access token is needed. Never commit
credentials, browser logs or temporary files to the data branch. The main
branch continues to ignore local data.

After successful collection and cache persistence, the job stages exactly
four files to `catalogue-data:data/output/` with stable names:

- `boosteroid-curated.csv`
- `boosteroid-only_steam_curated.csv`
- `boosteroid-catalogue.html`
- `run-provenance.json`

The workflow enables `-S` / `--stable-timestamps` and seeds the previous
published CSVs into the workspace. Unchanged rows retain their previous
`collected_at` values; new or changed rows use the normal timestamp behavior.
Rows are ordered by collection and descending numeric Boosteroid ID. When
catalogue data and viewer sources are unchanged, the CSVs and HTML are byte-identical and only provenance changes. The HTML generator runs after successful curation inside the existing budget, and its failure prevents publication of the entire output set. Git retains the history in normal commits. The commit message and provenance record the workflow
run ID and attempt. If collection fails or exhausts its budget, the previous
published outputs remain unchanged, while new validated cache entries can
still be saved. A rejected push fails the run without force-pushing.
The ZIP remains an Actions artifact only; it is not committed to the branch.

Download `boosteroid-curated-<run ID>` from a successful run. It includes both
42-column curated CSVs, the standalone HTML and run-provenance.json (input filename and hash,
original data commit, pipeline commit, workflow run ID and attempt,
row and unique-ID counts). Artifacts
are retained for 30 days subject to repository settings.

Offline tests: `python -m unittest discover -s tests -v`. No automatic PR run
is configured by this workflow. The first trial (run #9) validated the CSV
and started Steam requests, then the owner cancelled to preserve quota.
The owner has since pushed the marked local cache to catalogue-data.
Runs #10 and #11 validated incremental cache persistence, resumption and
artifact generation. Runs #12 and #13 validated initial publication and
fast-forward replacement from the feature branch; they revealed timestamp
churn. The stable export mode requires a new manual validation on the
updated feature branch; no such run is launched by this change.

For template-only iterations or changes to the already-curated CSV pair, use the separate read-only **Generate Boosteroid HTML catalogue** workflow. It runs without enrichment and publishes an HTML/metrics artifact. See [HTML generation](../boosteroid-viewer-build.md). The enrichment workflow remains manual-only; its GITHUB_TOKEN pushes do not recursively trigger the HTML-only workflow, since it generates HTML inline.
