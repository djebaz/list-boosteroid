# GitHub Actions catalogue enrichment

The `catalogue-data` branch receives raw catalogue snapshots. Upload the unmodified
Orion export to `data/`, retaining its `boosteroid-catalogue-YYYY-MM-DD.csv` filename.
For example, `data/boosteroid-catalogue-2026-12-11.csv`. The workflow selects the
latest valid date from the filenames at the selected data commit. Replace the same
file for another export on the same day. No manual renaming is needed. Do not
upload browser logs, credentials, caches, or generated outputs. Do not merge the
data branch into main.

The **Enrich Boosteroid catalogue** workflow runs on pushes changing a matching dated CSV
and can be launched manually after its definition exists on main. Select the
catalogue-data branch when launching manually to reuse the same branch-scoped
Steam caches as automatic runs. It reads the triggering data commit on push
and the current catalogue-data tip on manual dispatch. Python code is checked
out from main separately. The workflow definition must exist on the data branch
for push triggers; synchronize that file when changing the workflow on main.
The data branch is not intended to be a security boundary: only trusted
repository writers should have access to it.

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
subject to repository settings. PR runs execute the existing offline tests only.

Live Steam access from GitHub runners and cache reuse remain to be validated.
