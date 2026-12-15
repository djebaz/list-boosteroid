# Catalogue data

The private main branch owns the fixed-name raw CSV at input/boosteroid-catalogue.csv, the allowlisted English/France Steam caches under cache/, the private price state and reports under steam-price-watch/, and the five fixed generated files under output/. Upload the raw CSV directly to main. Do not edit generated files by hand.

output-test/ is a single shared private mirror of the latest eligible successful PR build, including its provenance. It is not a production input and is never published. PR state lives in separate one-day Actions artifacts; PR commits must not modify tracked data paths.

Local audits, diagnostics, temporary files, credentials and browser authentication headers are not tracked. See the [Actions guide](../devdocs/guides/github_actions_enrichment.md) for the manual initial cutover and validation.
