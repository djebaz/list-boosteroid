# GitHub Actions catalogue enrichment

The `catalogue-data` branch stores dated raw catalogue snapshots and the
reusable Steam cache. Upload the unmodified Orion CSV to `data/`, retaining
the `boosteroid-catalogue-YYYY-MM-DD.csv` filename. The workflow selects the
latest valid filename date. Replace the same file for another export on the
same day. Do not merge the data branch into main.

The **Enrich Boosteroid catalogue** workflow is manual-only. Uploads, pushes,
pull requests and cache commits do not start enrichment. Once merged into
main, use Actions > Run workflow and choose the maximum job duration:
5 (default), 10, 15 or 30 minutes. The job uses a standard Linux runner.
The collection/curation subprocess stops before the hard job timeout,
reserving 90 seconds for cache persistence and artifact upload. A budget
exhaustion fails the run rather than publishing incomplete CSVs. Dispatch
again to resume from committed entries. Hard cancellation, insufficient time
to push, or runner failure can still prevent persistence.

The job checks out the trusted Python pipeline from main and the latest data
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
credentials, browser logs, local manifests, temporary files or generated CSVs
to the cache branch. The main branch continues to ignore local data.

Download `boosteroid-curated-<run ID>` from a successful run. It includes both
42-column curated CSVs and run-provenance.json (input filename and hash,
original data commit, pipeline commit, row and unique-ID counts). Artifacts
are retained for 30 days subject to repository settings.

Offline tests: `python -m unittest discover -s tests -v`. No automatic PR run
is configured by this workflow. The first trial (run #9) validated the CSV
and started Steam requests, then the owner cancelled to preserve quota.
The owner has since pushed the marked local cache to catalogue-data.
Full enrichment, incremental Git persistence and budget behavior require
a manual end-to-end run; no such run is launched by this change.
