# Catalogue data

The private main branch owns the fixed-name raw CSV at input/boosteroid-catalogue.csv, the allowlisted English/France Steam caches under cache/, the private price state and reports under steam-price-watch/, and the five fixed generated files under output/. Upload the raw CSV directly to main. Do not edit generated files by hand.

output-test/ holds the latest eligible successful preview on each PR branch, including its provenance. These generated test files may be squash-merged normally into main. They are never production inputs or public publication sources, and test-only commits do not trigger collection or the offline suite. PR caches live only in separate one-day Actions artifacts. PR commits must not modify the raw input, production cache, price state or production output paths.

Local audits, diagnostics, temporary files, credentials and browser authentication headers are not tracked. See the [Actions guide](../devdocs/guides/github_actions_enrichment.md) for the manual initial cutover and validation.
