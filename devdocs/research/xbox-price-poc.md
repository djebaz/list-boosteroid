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
