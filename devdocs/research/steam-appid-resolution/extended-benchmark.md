# Shared identity resolver: extended benchmark

This is research for [PR #43](https://github.com/djebaz/list-boosteroid/pull/43), related to [issue #42](https://github.com/djebaz/list-boosteroid/issues/42). It does not change the production CSVs, grouping, cache, collectors, viewer, or Actions. The [first report](research-report.md) and its 29-row reviewed reference remain historical evidence.

## Results

The [masked live capture](extended-capture.json) processed **291 rows**: 278 scored game identities, 12 unscored challenge rows and one event. The [summary](extended-summary.json), [scoring reference](extended-references.json) and [warm evidence](extended-local-evidence.json) are separate from discovery.

| Mode / policy | Correct | Incorrect | Unscored accepts | Precision (scored) | Coverage (278) | Review | Unresolved | Rejected |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold / strict | 216 | 0 | 0 | 100% | 77.7% | 65 | 9 | 0 |
| Cold / relaxed | 257 | 0 | 0 | 100% | 92.4% | 24 | 9 | 0 |
| Cold / identity-first | 262 | 0 | 3 | 100% | 94.2% | 16 | 9 | 0 |
| Assisted / strict | 228 | 0 | 0 | 100% | 82.0% | 58 | 4 | 0 |
| Assisted / relaxed | 270 | 0 | 0 | 100% | 97.1% | 16 | 4 | 0 |
| Assisted / identity-first | 274 | 0 | 3 | 100% | 98.6% | 9 | 4 | 0 |

Each row of the table also has one not-applicable festival. No row ended in outright rejection in the live cohort; individual candidate conflicts and synthetic negative cases are tested separately. The cold capture took **428.750 s**, with **577 requests** (306 search, 271 appdetails; no recorded HTTP, transport or decoding errors). The comparative replay for **both** modes took **0.656 s** and made **zero additional requests**. That is replay time, not an estimate of live assisted latency. No independently visible catalogue donor was found for this sample once the target rows were removed; assistance came from the warm cache, and made local decisions on 256 rows. In particular, relaxed warm matched all 250 holdout references, a cache-screened result and not independent evidence of general precision.

On the original 28 verified products, strict matched 16, relaxed 20 and identity-first 24, cold and assisted alike. The earlier separate 17/28 capture used a different normalizer, company rule and request run, so 20/28 is not a controlled attribution to normalization alone. On the 250-row **cold holdout**, strict matched 200, relaxed 237 and identity-first 238.

### Failure modes and decision

- **Partial company credits mattered most.** Cold strict sent 41 rows to review for company-set conflicts; relaxed recovered all 41 with another credit still corroborating the match. Examples are Black Ops 6 (expanded developer credits), MindsEye (publisher changed but developer matches), and Shadow of War (WB Games vs Warner Bros. Games with matching developer).
- **Dropping company evidence buys little on the holdout.** Identity-first added just one cold holdout match (Subnautica: Below Zero), and four original matches including No Rest for the Wicked and Psychonauts 2. It also auto-accepted three unscored challenge rows: Nioh: Complete Edition, FATAL FRAME II: Crimson Butterfly REMAKE, and Crime Scene Cleaner: Prologue. Those are not counted as errors or correct matches. This is the key risk of accepting on title and type alone.
- **Search and edition limits remain.** Every cold policy had nine unresolved rows, seven title-variant reviews, three incomplete-or-competing reviews, and six explicit variant reviews. Standalone CS:GO and Sea of Thieves: 2025 Edition had no comparable candidate; Forza Horizon 4 and Benedict Fox surfaced near matches without sufficient identity evidence. Existing approved mappings can handle those known exceptions without fuzzy matching. Heavy Rain Demo and Sealbreakers Playtest were held for review, not mapped to their parent.

**Prefer relaxed for the next validation round**, with strict retained as a comparison and identity-first used for review suggestions only. Relaxed gained 41 cold matches without a measured wrong match or an unscored automatic acceptance. Before production, independently adjudicate the no-company subset and run a deliberate wrong-product/homonym challenge plus a fresh holdout drawn from missing-URL rows, not just cache-screened positives. Keep source/edition conflicts fail-closed; do not broaden title equivalence to improve the score.

## What is reused

| Existing code | Reuse or boundary |
| --- | --- |
| `game_identity.py` | `SUFFIX`, `title_tokens`, `normalized`, `first_word` and `identity_decision` supply the identity and discovery keys, including numeric equivalence and explicit year, sequel and edition conflicts. Do not call `group_ids` to decide Steam identity: a group is for catalogue membership, not new storefront attribution. |
| `discover_cross_store_groups.py` | Reuse its shared exact/first-word keys for discovery only. Its full snapshot join, historical candidate retention, ranking and group consensus serve cross-store donor review. Do not invoke that workflow or let similarity/rank approve a product. |
| `audit_cross_store_matches.py` | Reuse `source_rows`, `steam_appids`, `companies` and the audit fingerprint for visible donor provenance. Adapt source comma-separated credits into the audit helper's pipe input. Broad variant/field-copy gates, curated donor completeness and transferable owner approvals govern metadata sharing; they are not positive storefront identity evidence. |
| `fetch_steam_appdetails.py` | Reuse `pace_request_starts`, English/France locale, default 30 and ceiling 90 requests/minute. Memoize terms and AppID validations in memory. Stop requests on HTTP 429 or budget exhaustion; this study does not copy production retries, output manifests or caches. |
| `steam_playtests.py` | Reuse `PLAYTEST_SUFFIX` and positive integer `related_appid`. Route explicit variants to review in this game-only experiment. The production child/parent lookup starts with a known source ID and verifies Steam-declared relationships; never use the parent as an inferred AppID for the child. |

[PR #9](https://github.com/djebaz/list-boosteroid/pull/9) and the [architecture contract](../../architecture/pipeline.md) document owner review of grouping in that snapshot. Those decisions are not used as gold storefront labels or fed to discovery. Existing grouping and cross-store regression suites are unchanged.

## Resolution order and policy

1. A unique validated-format upstream Steam app link is an existing reference, not a new inference; report its origin and do not claim remote validation. Conflicting links and explicit variants go to review. Where there is no upstream link, an explicitly supplied reviewed CSV can provide an AppID independently of cache, with exact Boosteroid ID/title, canonical-domain AppID link and evidence checked. A stale record goes to review. This is a research bridge, not a production registry.
2. With optional warm evidence, use exact shared title keys against independently visible catalogue donors and the English/FR cache. More than one local AppID goes to review. Source rows alone are not game-type proof: validate an uncached donor through appdetails if live research is enabled. The blind capture is a separate command that does not read local evidence at all.
3. Use keyless Steam Store search with the source title minus its storefront suffix. Try the shared title tokens as a second query when different and when the first query has no exact identity key. Retain the searchable app IDs and titles in the response projection, but request appdetails only for exact normalized discoveries. Same-first-word neighbours provide review or rejection evidence, not acceptance. Appdetails must say `game`, return the requested numeric AppID, and independently agree on title identity. A failed same-title validation or incomplete search blocks automatic acceptance; multiple still-viable exact candidates always go to review.
4. Score the same evidence under three policies: **strict** requires one company intersection and no differing non-empty corresponding sets; **relaxed** requires one intersection and allows conflicts; **identity-first** does not gate on companies. All policies reject explicit product/identity conflicts, and cannot use rank, fuzzy similarity, editions, or parent substitutions to approve a different title. Distinct demos, beta/playtest and other designated product kinds have a review path rather than game acceptance.

The `resolve` command exercises precedence for one row; `--live` opts into research API calls. The masked benchmark never calls the trusted tier. No title-specific aliases or exception IDs are part of matching.

## Reference and separation

- **29 original rows** with the independently researched reference: 28 games and one event. None of their IDs or reference titles enter the capture process except the original masked query title. Exclude overlapping reference AppIDs and title keys from the holdout.
- **250 distinct holdout AppIDs** from the pinned 15 December 2026 raw snapshot, stratified 150 ordinary, 76 explicitly numbered/year-bearing, and 24 edition-bearing. Within each stratum use a stable SHA-256 rank of source row ID. A holdout positive must have a unique valid Steam link, a successful exact-ID cached Game record, the shared same-game decision, a corroborating company and no competing source AppID for that title. These are screened proxies, not freshly hand-verified identities. Selection favours existing canonical, above-threshold references and should not be extrapolated to all missing rows.
- **12 real unscored challenges** from screened-out links, with variant-labelled candidates preferred. Examples include Heavy Rain Demo linking to the base game, Sealbreakers Playtest linking to its parent, Wolfenstein Global Edition conflicting with the cache title, and ambiguous differences such as Nioh's missing company corroboration. A cached disagreement is a reason to quarantine the reference, not evidence that the upstream URL is definitively wrong. An automatic match here is reported as unscored, not a false match or a correct match. Mocked offline tests supply deliberate near-misses with explicit expected outcomes.
- **Cold** collection consumes a physically separate file containing only row ID, title and source companies. No source links, reviewed mappings, catalogue donor index, cache or scoring reference are opened. Steam responses are projected once and replayed for all policies.
- **Assisted** scoring explicitly enables a warm title-to-cache index and visible catalogue donors, excluding held-out source rows as donors. The cache can contain the correct product and is the same historical cache used to screen references. This intentional overlap measures reuse with a populated cache, not independent retrieval accuracy. No reviewed mappings are supplied to either measured strategy. Local decisions precede cold fallback; fallback is replayed, not requested twice.

## Reproduction

Use the raw CSV blob and SHA in the first report, and the English/FR cache at repository commit `220d2235c9a0cbcfec5f69fc621f3d38342bd64b`. Materialize the dated raw snapshot from `catalogue-data` without changing bytes and use that read-only path in `$Snapshot`. Run from this repository's root. The checked-in benchmark evidence is intentionally separate from production data.

```powershell
$Evidence = 'devdocs/research/steam-appid-resolution'
$Audit = 'data/audits/steam-appid-benchmark-repeat'
python tools/benchmark_steam_appid_resolution.py prepare $Snapshot data/cache/steam-appdetails "$Evidence/verified-mappings.csv" $Audit
# Research only; do not run this as a test. Use a new output directory per run.
python tools/steam_appid_resolution_poc.py "$Audit/targets.json" "$Audit/capture.json" --rate 90 --budget 650
python tools/benchmark_steam_appid_resolution.py replay "$Audit/capture.json" "$Audit/references.json" "$Audit/local-evidence.json" "$Audit/replay.json"
# To reproduce recorded decisions without Steam or local cache:
python tools/benchmark_steam_appid_resolution.py replay "$Evidence/extended-capture.json" "$Evidence/extended-references.json" "$Evidence/extended-local-evidence.json" "$Audit/recorded-replay.json"
```

The capture contains only masked inputs, search projections, queried IDs, minimal appdetails identity fields, request statuses and timing. Replay returns candidate identities, normalized titles, corresponding company sets/intersections/conflicts, decision reasons and the score per stratum. The references file is loaded only during replay for scoring, never live discovery. Precision is correct / (correct + incorrect) among scored automatic matches; coverage is correct / verified references. Search result limits and region changes can obscure a viable or competing match. Zero observed errors on a finite sample does not establish production-grade precision.

## Future integration audit (not implemented)

| Stage | Current behaviour and gap |
| --- | --- |
| Metadata collection | `--appid-map` accepts a plain Boosteroid-ID → AppID object, after filtering input by `platforms` containing Steam. URL wins over map. The input manifest records lookup values, but the argument does not fix a blank launch-platform field, nor establish registry provenance or validate a link conflict. |
| Enrichment | Applies the platform gate then extracts AppID from the raw `store_urls`; a warmed cache alone leaves a missing URL row `missing_appid`. The current playtest manifest path is not a general AppID map. |
| Steam-only export | Uses the same platform predicate. A row explicitly identified as Steam but lacking an ID remains in the subset; a blank platform is excluded, even if a reviewed AppID exists. Platform recovery in #42 is separate. |
| Price refresh | Derives the scan universe from the raw platform and Steam URL. It never consults `--appid-map`; recovered IDs need a shared validated identity input with existing EUR/same-AppID protections. |
| HTML / grouped metadata | Reads curated CSVs, not the collector map or raw cache. A donor must have a canonical curated Steam link matching its AppID. Keep original versus recovered provenance distinct; do not fabricate an upstream pair or change grouping. Viewer publication stays independent of collection. |

Recommendation: store a reviewed, versioned registry outside the Steam metadata cache (Boosteroid ID, source identity fingerprint, canonical Steam AppID, evidence, reviewer/date, decision and provenance). Derive the collector's narrow JSON map from it, with upstream link precedence and conflict reporting. A later issue should design a shared identity view for collection, enrichment, Steam selection and price refresh and choose how to carry viewer provenance without a silent CSV schema change. For cold runs, load reviewed entries before searching; persist approvals, not raw search guesses. Keep ambiguous or unknown cases reviewable and do not share availability or ownership across variants.
