# GitHub Actions catalogue builds

## Normal operation

Upload the unmodified English-header Orion/Brave export directly to main as
`data/input/boosteroid-catalogue.csv`, replacing the same file. Git records its
history; do not upload data through a PR or to the archived catalogue-data branch.
The private repository remains private.

The four top-level workflows are Build Boosteroid catalogue, Offline checks,
Publish Boosteroid catalogue to Pages, and Build Orion extension. The reusable
build job is not a separate user-facing workflow.

| Trigger | Build | Offline suite | Public publication |
| --- | --- | --- | --- |
| Authoritative raw CSV only on main | Update catalogue + prices | No; build validates the actual input and output | After validated persistence |
| Authoritative raw CSV plus code, workflow or test changes on main | Update catalogue + prices | Yes | After validated persistence |
| Relevant main source/workflow push without raw CSV change | Update catalogue | Yes | After validated persistence |
| Tests-only main change | None | Yes | No |
| Orion-only change | None | Yes for relevant source | No; independent packaging |
| Docs/generated-only change | No heavy job | No | No |
| Relevant same-repo draft PR | Private preview | No | No |
| Relevant ready PR | Private preview | Yes | No |
| PR becomes ready | No duplicate build | Yes if relevant | No |
| Manual catalogue dispatch | Selected mode | No separate suite | Main only |
| Monday/Thursday 21:00 Europe/Paris | Price refresh on main | No | After validated persistence |
| Manual offline dispatch | None | Yes, including draft branches | No |

A complete Git diff classifies changes, including both names of renames. Test outputs under data/output-test/ are mergeable; all production data paths remain protected. A
protected-path violation rejects a PR preview or Orion package, even on manual catalogue dispatch. The trusted base guard runs for ready PR events; it inspects PR diffs without running PR code and posts a status on the exact PR head. Drafts run neither the trusted guard nor the Offline classification and test jobs. Repository
protection must independently enforce that status before rollout; the GitHub
ruleset endpoint was unavailable for this private repository on the current
plan, and branch-protection read access was denied. This is a rollout blocker,
not verified enforcement.

## Manual modes and outputs

Use Build Boosteroid catalogue > Run workflow and choose the desired branch:

- **Update catalogue** (`incremental`, default): collect missing metadata and tags, curate, render, validate.
- **Update catalogue + prices** (`refresh_prices`, main only): also refresh French EUR prices and regenerate outputs.
- **HTML only** (`html_only`): render and validate using compatible existing curated CSVs and
  price history, with no Steam requests. A PR requires its own previous successful
  curated pair; a non-PR feature branch can use the current production pair.
  A main HTML-only build can publish while a raw-input update awaits enrichment,
  provided its pinned curated state and rendering source remain current.

Manual and scheduled runs show the selected mode in their names. Main pushes start with an automatic rebuild title; the production job and summary show the effective mode once the full diff has been classified. Provenance uses stable internal mode IDs.

The budget remains 3, 5 (default), 10, 15 or 30 minutes. Price batches are 200
(default) or 100. Scheduled runs use Paris local time including DST. Ordinary
builds cannot mark an outstanding scheduled price refresh complete; a failed
refresh is reported, and a subsequent build warns if the last scheduled slot is
still outstanding. Manually retry refresh_prices as needed.

Production reads current main data into its own workspace, validates the English/FR
cache, and persists the approved cache entries, both CSVs, HTML, JSON and
run-provenance.json only to main. A validated price refresh also persists
state.json, changes.csv and summary.json. Partial collection can retain validated
cache entries without replacing outputs. Publication consumes the exact persisted
validated production artifact, never a preview; it rechecks freshness before
pushing only index.html to the public repository.

Each PR restores its own one-day cache artifact or, on failure to restore it,
initializes from current main. Subsequent runs reuse their own cache; no PR
cache enters production. Successful previews retain individual raw CSV/HTML/JSON
downloads and a separate output bundle for one day. The trusted publisher's
private preview job commits the complete fixed-name set to data/output-test/
on the originating PR branch, and maintains a bot-owned PR status comment with
the exact source, committed snapshot and raw links. On successful persistence it posts a dedicated `catalogue/preview-saved` status on the generated commit, linking to the source build. This confirms files were saved; it does not transfer or replace Offline checks. Failed or stale runs leave
that PR's last successful output intact. Different PRs never overwrite one
another. The test-output directory can be included in an ordinary squash merge;
on main it is inert, not a production input or public publication source.
The trusted preview writer validates the exact output-path allowlist and creates a generated-only commit without a CI skip marker, so a later Ready for review event can launch the full Offline suite on that head. On synchronize, the classifiers inspect the pushed delta as well as the cumulative PR diff: doc-only and generated-preview-only updates do not rebuild or run the full suite. The trusted guard uses the full PR diff when the PR is ready. Explicit manual dispatch is still available.
The source run identifies the source commit before the generated-only commit;
required checks on the final mergeable HEAD must be verified separately.
GitHub can leave required checks pending when workflows are skipped; do not
configure intentionally skipped workflows as required without a separately
verified final-head check contract. Do not present a previous HEAD's check as
a new execution. The writer runs trusted main code, so live confirmation of
the new behavior requires a subsequent preview after this change lands.

Production and preview builds have independent concurrency groups; production builds and the public publisher share a queued main-writer group.
Each PR output writer has its own queued branch group and verifies the exact
current PR head before a normal fast-forward push. It never writes main. GitHub's
queue: max avoids ordinary pending-run replacement (up to 100 pending jobs).
Human push races fail rather than force-pushing; retry with current main.

## Generated byte integrity

Curated CSV exports use LF line endings, including quoted multiline fields, with the existing UTF-8 BOM and semicolon schema. Raw CSV readers continue accepting CRLF and LF. Before committing production outputs, verify the Git index bytes against the validated workspace files, including provenance and refreshed price reports. The publisher still compares exact SHA-256 fingerprints of committed files and the validated bundle; do not normalize at verification time. Historical raw inputs and cached responses are not rewritten.

## Actions job summaries

The reporting contract originates in PR #35 / issue #34. It applies to the
consolidated workflows rather than resurrecting the retired catalogue-data or
standalone HTML workflow. A successful main HTML-only build is now eligible for
the independent publisher; a preview is never eligible.

The unified build summary starts with the actual private persistence result
and Pages eligibility, not deployment. It distinguishes the trigger, pipeline
revision and pinned input snapshot, then reports cache inventory/coverage,
collector outcomes, the actual all-platform and Steam CSV row and column
counts, Steam tag counts, grouping, HTML/JSON size, generation and validation.
The Catalogue changes table compares the exact saved pre-build curated baseline
with each validated CSV by Boosteroid ID. It counts added, changed, removed and
unchanged entries, excluding collected_at, row order and line-ending differences;
schema additions compare absent fields as empty and are explicitly noted.
Missing/malformed/duplicate-ID baselines are unavailable, never inferred as zero.
Production links identify immutable committed files; preview links identify the
one-day raw artifacts. The price schedule reports the last recorded successful
production refresh and latest scheduled slot; ordinary runs do not complete it.

The independent publisher reports the source run and attempt, snapshot,
verified hash, private integrity/freshness checks, public push or unchanged
result, destination commit and live HTTPS verification separately. It never
claims a successful deployment after a failed HTTPS check. The trusted PR
output writer reports the tested source and generated-only commit separately.
Orion reports the manifest name/version, actual packaged commit, ZIP checks,
size and direct download, without claiming physical browser validation.

Every summary renderer writes the exact bounded Markdown to the step summary
and a prefixed copy to the job log under Rendered job summary. Review the
actual emitted Markdown against the input metrics, not just the successful
summary-step conclusion. No raw CSV contents, credentials or diagnostic dumps
are included. Missing files and skipped stages must not be reported as zero
or passed.

Offline checks report test execution totals and duration, a reconciled per-module
breakdown, JavaScript check outcomes and bounded failure excerpts. Incomplete or
unreconciled unittest logs do not produce guessed pass counts. The classifier
explains whether the offline suite is scheduled or skipped and why. The trusted
protected-path guard reports the exact PR head/base, path counts, rejection
outcome and commit-status delivery separately; successful delivery is not proof
of independently enforced repository protection.

## One-time manual cutover (issue #37)

There is no migration helper or workflow. The new build requires the fixed raw
input and valid marked caches on main. Before enabling the new production build,
review the independent merge guard and write permissions. Do not merge the
archive branch into main or import a preview output as production.

1. Record the current main SHA, last known-good production data snapshot SHA,
   catalogue-data head SHA and public deployment SHA. Retain catalogue-data as a
   read-only historical/rollback reference. Do not upload new data to it.
2. Create a local detached worktree
   at the verified production data snapshot. Copy the newest validated raw CSV
   to data/input/boosteroid-catalogue.csv on main, and copy only the existing
   allowlisted English/France cache entries and private price history. Inspect
   markers, exact App IDs, and staged paths. Do not copy previous generated
   outputs, diagnostics or PR test outputs. The historical shared cache had
   legacy PR contributions; treat the reviewed snapshot as the initial baseline,
   with strict PR isolation starting at cutover.
3. Commit the verified data transfer directly to main using normal Git. This
   can be done before merging the reviewed implementation to seed private PR
   testing; the legacy main .gitignore requires explicit force-add of only the
   reviewed files, and the old trigger does not watch the fixed-name input.
   After merge, the relevant workflow update triggers the new production build;
   if transferring after merge, the raw upload triggers it instead. Verify source counts,
   output hashes, both locale markers, price history and the private output set.
   The first build may have no previous curated CSV timestamps to reuse; subsequent
   incremental builds preserve stable timestamps.
4. Verify the independent publisher serves the exact validated production HTML.
   Run the trigger matrix, manual modes, PR cache recovery and failure/expiry
   smoke checks. Keep the public site's last valid output if a build fails.
5. Only after owner verification, retire the obsolete storage branch if desired.
   Preserve its history in a named archival reference or tag before deletion.

Rollback: keep the old main code SHA and archived data commit available. If
cutover fails, stop new uploads/refreshes, retain the last valid public HTML, and
revert the workflow changes through a reviewed change; restore the legacy
production route only after verifying the archived snapshot. Never force-push
main, publish a PR preview, or delete historical data as part of rollback.

## Historical validation

The following is historical pre-cutover evidence, not validation of the new workflow. The first manual trial (run #9) validated the CSV
and started Steam requests, then the owner cancelled to preserve quota.
The owner has since pushed the marked local cache to catalogue-data.
Runs #10 and #11 validated incremental cache persistence, resumption and
artifact generation. Runs #12 and #13 validated initial publication and
fast-forward replacement from the feature branch; they revealed timestamp
churn. Runs #15 and #16 verified stable CSV publication. Runs #17 and #18 verified the complete HTML integration: first publication added the HTML, and the repeat changed only provenance. See [full validation evidence](../boosteroid-viewer-build.md#full-catalogue-validation-11-december-2026).
