# Microsoft Store PC price probe (France)

Run from the repository:

```sh
python tools/xbox_price_poc.py
python tools/xbox_price_poc.py 9NVR4ZQKNBSB 9NJ67TQQ51Z0
```

The script makes one unauthenticated read-only request to Microsoft's
Display Catalog for at most 20 explicit Store IDs, market `FR`. It writes
`tmp/xbox-price-poc/prices.csv` and `prices.json`, replacing those two files
on each completed run. The directory is ignored by Git. The default inputs
are a fixed sample, not a scan or a title matcher; no workflow runs this
probe or reads its output. JSON also retains candidates in ambiguous cases.

For offline replay, add `--input-json path/to/local-response.json` and
optionally `--at 2026-12-21T19:50:00Z`. The input must be a Display Catalog
response; raw responses are not committed.

## Initial evidence (21 December 2026)

| Product | Microsoft Store ID | Public PC purchase price | Reference price |
| --- | --- | ---: | ---: |
| Superliminal | 9NVR4ZQKNBSB | €7.99 | €19.99 |
| Super Meat Boy 3D | 9NJ67TQQ51Z0 | €24.99 | €24.99 |
| Super Fantasy Kingdom (Game Preview) | 9MZ8B96NDG1T | €9.99 | €19.99 |
| Forza Horizon 5 Standard | 9NKX70BBCDRN | €27.99 | €69.99 |

The probe requires an active French EUR offer with both `Purchase` and
`Browse` actions, Windows Desktop eligibility, a non-trial SKU and a positive
purchase price. Multiple distinct eligible offers are flagged, not resolved
by choosing the lowest price. Zero-price entries are not labeled free, and
Game Pass membership is not inferred. Super Meat Boy and Forza include
zero-price purchase actions that are not browseable retail offers; Super
Fantasy Kingdom also includes a separate trial SKU.

This is a small sample, not a guarantee that the undocumented endpoint or these
heuristics cover the Microsoft Store. Before publishing prices, validate
store-ID coverage, bundles, edge cases and usage terms. The existing Steam
collector, catalogue pipeline and public site are unchanged.

## Review the catalogue locally

From the branch, no API key is needed:

```sh
python tools/xbox_catalogue_review.py --discover
```

The helper reads `data/input/boosteroid-catalogue.csv` without writing to it.
Omit `--discover` to check only existing Microsoft Store links. Add
`--max-batches 2` for a short first pass; if a run pauses on that budget or a
network error, append `--resume` with the same CSV and discovery mode within
two hours to reuse the completed batches. A run without `--resume` starts a
new measurement. `--catalogue path/to/snapshot.csv` can select another local
Boosteroid export.

Open `tmp/xbox-price-poc/review.csv` in a spreadsheet. It has separate
`match_status` and `quote_status` columns so an exact title can still lack a
public PC purchase price. To review missing links, filter for
`title_candidate` or `ambiguous_title`; compare the Boosteroid title,
Microsoft title, publisher, developer, Store ID and linked product page.
An existing Store link with a title discrepancy is flagged as
`review_direct_identity`. The matching rules come from `src-py/game_identity.py`;
no game-to-Store-ID mapping or exceptions are encoded in the tool.
Different editions, multiple candidates and missing prices are not guessed.

`review.json` retains full review rows and clearly records a partial run;
`review-checkpoint.json` keeps completed requests and their observation times.
All three files are overwritten in place in the existing ignored directory,
with no per-run folders. The original `prices.csv` / `prices.json` probe is left
unchanged. The PC Game Pass list is only a candidate discovery source, not proof
of subscription access, and this POC does not resolve series/edition hub pages
automatically. No automatic approvals, publication, or CI integration.

### Look outside Game Pass

```sh
python tools/xbox_catalogue_review.py --discover --store-search
```

`--store-search` queries Microsoft's public PC Store search in market `FR`,
not the Game Pass list. It looks up targets with no price from a direct link
or PC-index candidate. The request keeps the existing query title. The result
filter compares the text before the first parenthesis or pipe only when the
remaining pieces identify the platform (for example `(PC)`, `| Windows 10`,
`(Win)`, or `(Windows Version)`). It also recognizes unbracketed labels such
as `for Windows 10` and `- PC`. An explicit Standard label can appear before
or after the game title. Game Preview, bundles and different editions are
not treated as the base game, and Windows Desktop purchase eligibility is
still validated separately. A linked or indexed price can still be checked in the flat CSV along
with any supplemental Store suggestions. With `--store-search` alone, no
Game Pass request runs; paid offers still work and the subscription field
stays unknown.

`pc_game_pass` is separate from the price: `listed` means the exact Store ID
is in the retrieved French PC index, `not_listed` means that exact ID was not
present (not a guarantee about related editions), and `unknown` means there
is no ID or that index was not retrieved. Original links, including their
source locale, are preserved; requests and generated verification links
always target France.

The review tool runs both Store title searches and product batches with up to
four simultaneous requests and no fixed sleep between them. Use `--workers 1`
for sequential use or choose a limit from 1 to 8. On a network error, it stops
starting new requests, saves successful in-flight responses, and leaves
failed or unstarted work for `--resume`.

Store title searches default to 25 new requests per invocation and are
checkpointed individually. If it pauses at that limit, append `--resume`.
You can also resume a recent earlier `--discover`-only run on the identical
CSV with `--discover --store-search --resume` to reuse its existing results.
The CSV column `store_search_raw_titles` lists the original Store result
titles next to the Boosteroid title, before product and title filtering.
It shows `(no results)` if Microsoft returned no titles; a blank means
there is no recorded raw response (including cached positive searches from
older runs). The JSON report stores these titles as a list.
On resume from a recent version-2, version-3 or version-4 checkpoint, earlier empty
searches are retried with the new platform filter. Previously matched searches and
fetched offers are kept. The Store search index is not exhaustive; no result does not prove that the
game cannot be bought.


### Game versus add-on

The price probe requires a `Game` product type and rejects an explicit
non-game product kind, regardless of broad marketing categories. It only
considers full non-trial SKUs and still requires an active PC purchase offer.
This excludes Microsoft add-ons of kind `Durable` and other non-game offers.
A game bundle may itself be of kind `Game`; that does not make it the base
game or remove the separate catalogue identity check. On the first resume
with this selector, saved title searches are kept, but product quotes are
fetched again to validate their product kinds.


### Offer identity and report consistency

Only identical SKU and availability records are deduplicated. Separate
availability IDs, differing records, or missing offer identifiers remain
ambiguous, even at the same price; they do not produce a quoted price.
The first resume after a selector change revalidates product quotes while
keeping completed title searches.

Both tools keep flat filenames. They stage JSON and CSV before replacing either,
then replace the canonical JSON last. The top-level JSON `report_run_id` must
match the same column in the CSV. If an interruption occurs between file
replacements, use the intact JSON as the reference and rerun to regenerate the
pair. Two separate files are not a single atomic transaction.
