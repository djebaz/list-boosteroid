# GitHub Actions catalogue enrichment

The `catalogue-data` branch receives raw catalogue snapshots. Upload the unmodified
Orion export to `data/`, retaining its `boosteroid-catalogue-YYYY-MM-DD.csv` filename.
For example, `data/boosteroid-catalogue-2026-12-11.csv`. The workflow selects the
latest valid date from the filenames at the selected data commit. Replace the same
file for another export on the same day. No manual renaming is needed. Do not
upload browser logs, credentials, caches, or generated outputs. Do not merge the
data branch into main.

The **Enrich Boosteroid catalogue** workflow is manual-only to protect the
private repository's GitHub Actions allowance. Uploads, pushes, pull requests,
and workflow edits do not start enrichment. After merging the workflow into
main, launch it explicitly from Actions using the Run workflow button. Select
the catalogue-data branch to reuse any existing branch-scoped Steam caches;
the matching workflow definition is also maintained there. Each dispatch reads
the current catalogue-data tip, with Python code checked out from main.
Only trusted repository writers should have access to these branches.
Before launching a cold-cache collection, budget for roughly an hour at the
current request rate. Do not dispatch until the cache and runtime budget are
acceptable; the existing three-hour job timeout is not a cost-control budget.

The input is validated and copied byte-for-byte to the normal local input path.
The workflow runs the existing appdetails collector at 30 requests/minute,
reuses English/France caches, then runs the curator with tag fetching enabled.
Missing verified Steam IDs remain in the output; request failures stop the run,
with the cache saved where possible for retry. No historical manual availability
audit or App ID mapping is supplied. Cached prices are not automatically refreshed.
Cache retention and eviction depend on GitHub; the initial collection may be lengthy.
No extra token or Boosteroid credentials are required.

Download the `boosteroid-curated-<run ID>` artifact from a successful run. It
contains both 42-column CSVs and run-provenance.json (input filename, hash, data commit,
pipeline commit, row and unique-ID counts). Artifacts are retained for 30 days
subject to repository settings. Offline Python tests can be run locally with
`python -m unittest discover -s tests -v`; no automatic PR run is configured
by this workflow.

The first push-triggered trial validated the CSV and started Steam collection,
but the owner cancelled it to protect the Actions allowance. Full output and
cache reuse remain unvalidated. Cache seeding and a tighter execution budget
are pending.
