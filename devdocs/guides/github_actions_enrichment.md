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
The collection/curation/HTML subprocess stops before the hard job timeout,
reserving 90 seconds for cache persistence, output publication and artifact upload. A budget
exhaustion fails the run rather than publishing an incomplete output set. Dispatch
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
- `boosteroid-catalogue.json`
- `run-provenance.json`

The workflow enables `-S` / `--stable-timestamps` and seeds the previous
published CSVs into the workspace. Unchanged rows retain their previous
`collected_at` values; new or changed rows use the normal timestamp behavior.
Rows are ordered by collection and descending numeric Boosteroid ID. When
catalogue data and viewer sources are unchanged, the CSVs and HTML are byte-identical and only provenance changes. HTML generation and deterministic verification run after successful curation within the existing budget. Any generation failure prevents publication of the entire output set, while the existing cache-persistence step still runs. Git retains the history in normal commits. The commit message and provenance record the workflow
run ID and attempt. If collection fails or exhausts its budget, the previous
published outputs remain unchanged, while new validated cache entries can
still be saved. A rejected push fails the run without force-pushing.
The ZIP remains an Actions artifact only; it is not committed to the branch.

Download `boosteroid-curated-<run ID>` from a successful run. It includes both
43-column curated CSVs, standalone HTML and compact JSON, and run-provenance.json (input filename and hash,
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
churn. Runs #15 and #16 verified stable CSV publication. Runs #17 and #18 verified the complete HTML integration: first publication added the HTML, and the repeat changed only provenance. See [full validation evidence](../boosteroid-viewer-build.md#full-catalogue-validation-11-december-2026).


## Standalone HTML catalogue

The new **Generate Boosteroid HTML catalogue** workflow builds the HTML from the
two existing curated CSVs, without enrichment. Production builds can publish
the fixed-name HTML and JSON to catalogue-data; feature builds are artifact-only.
See [HTML generation](../boosteroid-viewer-build.md). Enrichment now generates
HTML inline rather than relying on a recursive workflow trigger. The owner successfully dispatched runs #17 and #18 from the implementation
branch. Standalone manual dispatch and its production publication guards still
need verification after main registration.
