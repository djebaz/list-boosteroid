# Orion extension (iOS proof of concept)

The extension lives in `src-ext/` and adapts the existing Brave DevTools exporter.
No Boosteroid password, token, GitHub token, storage permission or server is required.
Sign in to Boosteroid normally; the exporter uses the current tab's session and only
makes same-origin catalogue requests. Authentication values are never stored or sent
to the extension background worker. The snippet and Python pipeline use the same launch-platform contract.

## Package and install

### GitHub Actions (recommended for iPhone)

Open the [repository Actions tab](https://github.com/djebaz/list-boosteroid/actions),
select **Build Orion extension** and open a successful run. Download
`orion-boosteroid.zip` under Artifacts directly to Files. The workflow publishes the
ZIP as-is (no outer ZIP) and verifies that `manifest.json` and the three runtime
JavaScript files are at its root. No credentials are needed. Artifacts are retained
for 30 days, subject to repository settings.

The run summary lists the packaged commit, extension version, ZIP verification and artifact link. Passing packaging checks do not establish Brave or physical iOS compatibility.

The build runs automatically on extension/workflow changes in pull requests to
`main` and pushes to `main`. Once the workflow exists on `main`, use **Run workflow**
to build a selected branch manually. Before merging, use the PR's automatic build.

### Local fallback

From the repository root, package the four runtime files with Python 3.11+:

```powershell
python -m zipfile -c orion-boosteroid.zip src-ext/manifest.json src-ext/loader.js src-ext/background.js src-ext/exporter.js
```

The archive must have manifest.json and the three JS files at its root. Transfer
the ZIP to Files on the iPhone. In Orion, enable third-party extensions and use
Extensions > Install from File if available in the installed version. Grant access
only to cloud.boosteroid.com. If installing from a ZIP is not supported, try selecting
manifest.json from the extracted folder where the browser permits it.

## Export

1. Open https://cloud.boosteroid.com and sign in normally.
2. Open the Catalogue view. Reload after installation if the export panel is absent.
3. Tap **Start export**, then change a catalogue filter without reloading the page.
4. Keep the tab in the foreground while it collects Catalogue and Install.
5. When the row count appears, tap **Save CSV** and check Orion Downloads or Files.
6. Rename/copy the result to `data/input/boosteroid-catalogue.csv` for the existing
   Python enrichment workflow.

The separate save tap supplies a fresh user gesture for mobile downloads. The CSV
uses the same 17-column schema, UTF-8 BOM, semicolon delimiter, quoting and collection
semantics as the Brave snippet. A cancelled, failed or incomplete export is not saved.
The panel exposes progress, cancellation, retry and completion. A new export
discards the previous in-memory CSV.

## Compatibility and validation

Orion's WebExtension support on iOS is partial. The loader injects a bundled
page-world script; a restricted Manifest V3 scripting fallback is attempted if
that fails. Neither path is guaranteed on a physical iPhone. If the panel cannot
load, verify site permission and reload. If capture times out, check that changing
the filter caused a fresh catalogue request; do not assume authentication succeeded.

Manual physical-device acceptance checks (not yet performed):

- Install the ZIP in Orion on iOS and verify the panel appears only on Boosteroid.
- Confirm a logged-in catalogue request is captured; check both collection totals.
- Tap Save CSV, verify the file opens from Files and matches the original CSV schema.
- Cancel an export and retry; verify an incomplete or cancelled result cannot be saved.
- Verify the saved CSV can be used as input to the existing Python collector's
  offline plan and curator dry-run.

No live browser/API checks have been performed by this implementation.
See https://help.kagi.com/orion/browser-extensions/ios-ipados-extensions.html for
Orion's extension support information.

`launch_platforms` is appended independently of the existing store-key/URL pairs. A single lookup per export serves both collections. Unknown platform IDs do not drop rows or generate URLs. Older 16-column exports remain readable.
