# GitHub Actions catalogue enrichment

The `catalogue-data` branch stores dated raw catalogue snapshots and the
reusable Steam cache. Upload the unmodified Orion CSV to `data/`, retaining
the `boosteroid-catalogue-YYYY-MM-DD.csv` filename. The workflow selects the
latest valid filename date. Replace the same file for another export on the
same day. Do not merge the data branch into main.

The **Enrich Boosteroid catalogue** workflow runs automatically for relevant
main pushes and same-repository pull requests. Triggers include dated raw CSVs,
the curator, the HTML template and workflow code. Manual dispatch remains available
with a maximum duration of 3, 5 (default), 10, 15 or 30 minutes.

Same-repository PR runs automatically perform the same private enrichment and
output persistence as manual feature-branch dispatches and main runs. They can
append cache entries and update the fixed-name curated CSVs, HTML, JSON and
provenance on catalogue-data; no manual dispatch is needed after a relevant PR
push. These runs share the existing write-enabled concurrency group and never
force-push. The private output may reflect a PR pipeline commit; consult
run-provenance.json for its identity. Fork PRs remain excluded.

On `catalogue-data`, a push touching a dated source CSV starts **Enrich catalogue-data uploads** using the trusted `main` pipeline. Public Pages can consume the exact validated build from that upload if it added or changed the selected snapshot, or from a successful **Enrich Boosteroid catalogue** run triggered by a push to `main`. PR and manual runs remain private. See the [publisher and Actions summaries](../boosteroid-viewer-build.md#publish-to-the-public-github-pages-site) for the public status and retry path.

The job checks out the selected pipeline commit and the latest catalogue-data
snapshot. It chooses the newest dated CSV from the pipeline checkout or
catalogue-data, using the pipeline copy for equal dates. It validates the source CSV and copies it byte-for-byte to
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

On success or ordinary collection failure, a run with write access attempts to append
validated new cache JSON files to catalogue-data using the built-in
GITHUB_TOKEN with contents write permission. Existing entries are not
overwritten or deleted. No commit is made if nothing is new. A non-fast-forward
push or branch protection rejects the save; no force push is used. Avoid
editing the data branch while a job is running, and pull before the next local
upload. No Actions cache or personal access token is needed. Never commit
credentials, browser logs or temporary files to the data branch. The main
branch continues to ignore local data.

After successful collection and cache persistence, a run with write access stages
five files to `catalogue-data:data/output/` with stable names:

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

Download `boosteroid-curated-<run ID>-attempt-<attempt>` from a successful run. It includes both 43-column curated CSVs, standalone HTML, compact JSON, and `run-provenance.json` (input filename and hash, source and pipeline commits, trigger ref and commit, workflow run ID and attempt, source counts, and HTML hash). Artifacts are retained for 30 days subject to repository settings.

The enrichment summary links the artifact and identifies the trigger, input, and private output status, with source rows and unique IDs separate from the two curated row counts. A successful eligible build is not itself a public deployment. The offline review summary reports the checked-out commit and check results, with short failure excerpts when available and a link to the full run. Neither summary is live browser validation.

Offline checks run separately from enrichment. The first manual trial (run #9) validated the CSV
and started Steam requests, then the owner cancelled to preserve quota.
The owner has since pushed the marked local cache to catalogue-data.
Runs #10 and #11 validated incremental cache persistence, resumption and
artifact generation. Runs #12 and #13 validated initial publication and
fast-forward replacement from the feature branch; they revealed timestamp
churn. Runs #15 and #16 verified stable CSV publication. Runs #17 and #18 verified the complete HTML integration: first publication added the HTML, and the repeat changed only provenance. See [full validation evidence](../boosteroid-viewer-build.md#full-catalogue-validation-11-december-2026).


## Standalone HTML catalogue

The manual **Generate Boosteroid HTML catalogue** workflow rebuilds HTML from
the two existing curated CSVs without enrichment. Use it for an explicit
HTML-only build. Automatic changes use Enrich, which builds HTML inline, so
the two workflows no longer start automatically for the same template change.
See [HTML generation](../boosteroid-viewer-build.md).
