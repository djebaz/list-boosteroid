# Workflow

Run commands from the project root in PowerShell. No installation required.
Paths below are examples; script defaults resolve from their own project location.

## 1. Boosteroid input

Run src-js/export_boosteroid_catalogue.js in Brave DevTools > Sources > Snippets
on the logged-in Boosteroid page. Change a catalogue filter without reloading,
then call await exportBoosteroidCatalogue() in Console.

Copy the downloaded file to data/input/boosteroid-catalogue.csv. It contains both
Catalogue and Install, all platforms, English headers, UTF-8 BOM and semicolons.
The Fanatical listing is a store view; all 241 entries checked on 2026-10-08 were
already present in Catalogue. This is a snapshot observation, not a permanent API guarantee.

## 2. Steam appdetails

```powershell
python .\src-py\fetch_steam_appdetails.py --plan
python .\src-py\fetch_steam_appdetails.py -r 30
```

Default input: data/input/boosteroid-catalogue.csv.
Default cache/output: data/cache/steam-appdetails/.
Requests use l=english and cc=fr. Cached responses are reused. The locale marker
prevents accidental reuse of old French metadata. -i and -o override paths.

Partial processing uses unique App IDs, not CSV rows. -s is zero-based skip;
-n is the number selected, INCLUDING cached IDs:

```powershell
python .\src-py\fetch_steam_appdetails.py -r 30 -s 500 -n 100
```

HTTP 429 triggers 60-second retries. A rate setting is a target, not a guarantee
of throughput or a statement of Steam's current quota.

## 3. Curated outputs and tags

```powershell
python .\src-py\enrich_boosteroid_csv.py -a .\data\audits\steam-availability\steam-availability-43.csv -f --force
```

Defaults:
- Input: data/input/boosteroid-catalogue.csv.
- Raw JSON: data/cache/steam-appdetails/raw/.
- Tags cache: data/cache/steam-tags/.
- Output: data/output/boosteroid-curated.csv.
- Additional output: data/output/boosteroid-only_steam_curated.csv.

-f integrates English community tags, reusing cached IDs. Requests are batched
(up to 100 IDs by default), with 300 ms pauses between batches. All supplied tags
are retained with aligned weights. Noisy tags are not automatically removed.

--dry-run performs no network requests or writes. -t takes an existing tagged CSV
for offline export and is mutually exclusive with -f. Without either, tags are blank.

Offline export to a different destination, preserving existing tags:

```powershell
python .\src-py\enrich_boosteroid_csv.py -t .\data\output\boosteroid-curated.csv -o .\data\output\preview\boosteroid-curated.csv -a .\data\audits\steam-availability\steam-availability-43.csv --force
```

Both preview outputs stay in data/output/preview/. Outputs cannot overwrite any
input CSV. -i, -j, -o and --tags-cache override the default paths.
--steam-only produces a single output. --force allows replacing generated files.

## 4. Standalone HTML catalogue

```powershell
python .\src-py\generate_catalogue_html.py
python .\src-py\generate_catalogue_html.py --check
```

Reads the two curated CSVs in `data/output/` and writes the deterministic
`boosteroid-catalogue.html`. The generator makes no network requests and preserves
the CSVs. See [viewer build notes](../boosteroid-viewer-build.md) for alternate
input/output locations, fixture preview, workflow triggers and validation.

## 5. Optional store-page audit

```powershell
python .\src-py\audit_steam_availability.py --help
python .\src-py\audit_steam_availability.py
```

Network operation: reads Steam-only curated rows that are paid, API-ok and have
no price. Saves store HTML and results.json to data/audits/steam-availability/.
It does not automatically regenerate the reviewed steam-availability-43.csv.
Review evidence before modifying that audit CSV. Empty prices alone do not prove
a game is unavailable. The imported audit is dated, not live status.

## Validation

```powershell
python -m unittest discover -s tests -v
```

Syntax, CLI help, tiny English CSV fixtures, collector plan, dual curator export,
stable timestamps and deterministic HTML generation have offline tests. Live
scraper/API behavior and owner browser/device checks are reported separately.

## Xbox / Microsoft Store PC prices (France)

Issue #58 adds a separate Xbox state and observation history to the existing
price-refresh mode. **Update catalogue plus prices** refreshes Steam and
Xbox on main. **Update catalogue**, **HTML only**, and ordinary PR previews
reuse saved Xbox prices. A same-repository PR changing the Xbox refresh code
automatically exercises Microsoft collection in its isolated Preview; it
does not run a Steam price scan or publish anything. The independent Xbox state is `data/xbox-price-watch/state.json`;
its scan diagnostics stay in a private Actions artifact, not in the published
HTML or the committed state. A skipped or failed request does not fabricate a
quote or erase the last verified observation.

Validate the source and the private Preview before merging the integration.
To inspect the real catalogue locally without publishing or touching
production state, run into an ignored location:

```powershell
python src-py/refresh_xbox_prices.py --input data/input/boosteroid-catalogue.csv --state tmp/xbox-price-watch/state.json --output-dir tmp/xbox-price-watch
```

The Prices table uses the lowest eligible verified price and its own storefront
and discount; the store filter also scopes the price history. Steam and Xbox
observations are plotted on a common scale. PC Game Pass is separate from the
purchase price. The standalone viewer can be checked locally with
`--xbox-price-state tmp/xbox-price-watch/state.json` and an explicit private
`--output` location.
