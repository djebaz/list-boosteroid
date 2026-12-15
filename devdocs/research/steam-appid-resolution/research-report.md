# Steam AppID recovery: reference review and live resolver benchmark

This is the historical first experiment. Its command below refers to the original script at commit `8a5fdc9`. For the current shared-identity resolver, replay instructions and comparative results, see the [extended benchmark](extended-benchmark.md).

## Result

The exact 15 December 2026 snapshot contains 2,307 rows. Filtering for a terminal `(Steam)` title suffix and empty `store_urls` produced exactly the 29 requested IDs: 22 Catalogue and 7 Install. The raw `platforms` field is blank for 27 of the 29, so it was not used to select this cohort. Source: local `origin/catalogue-data:data/boosteroid-catalogue-2026-12-15.csv`, Git blob `e10a04cf3db74855b03796f903dfaff6a4860975`, SHA-256 `13c04a3db2510f14ac1a8a2152db24180a8a1e668d6958b9659f6b31cfacca9f`. [Issue #42](https://github.com/djebaz/list-boosteroid/issues/42) establishes platform identity separately; this review only resolves Steam storefront product identity.

| Measure | Result |
| --- | ---: |
| Manually verified product mappings | 28 |
| Ambiguous / unresolved manual matches | 0 / 0 |
| Not applicable to game AppID recovery | 1 |
| Verified, normally listed store offers | 26 |
| Correct automatic matches / verified identities | 17 / 28 (60.7%) |
| Correct automatic matches / normally listed offers | 17 / 26 (65.4%) |
| False matches / automatic accepts | 0 / 17 observed |
| Automatic review / unresolved / rejected / not applicable | 8 / 3 / 0 / 1 |
| Requests (search / appdetails) | 56 (32 / 24) |
| HTTP, transport or JSON decoding errors | 0 |
| Live resolver elapsed time | 25.015 s |

**Reconciling 29 with 26:** Next Fest (3193) is a temporary event with many unrelated demos, not a game. Forza Horizon 4 (721) has a verifiable AppID and direct page, but is delisted and no longer purchasable. Counter-Strike: Global Offensive (54) has a verifiable standalone AppID and a direct free offer, but its publisher unlisted it from Steam search. Those three are outside the *normally listed store offer* cohort. Only Next Fest is excluded from product identity recovery; excluding the other two would discard verified identities. The expected 26 therefore describes a narrower cohort, not the maximum number of valid AppIDs.

## Reference method

I searched Steam and SteamDB, opened the actual Steam product routes and checked SteamDB app records for app type, ID and edition distinctions. I used the snapshot's developer and publisher when populated; differences are recorded rather than hidden. Some public Steam opens returned an age gate (MindsEye, No Rest for the Wicked, The Evil Within 2 and Valhalla): these are same-AppID redirects, not redirects to a different product. I used the indexed Steam product content, SteamDB and the live same-AppID keyless appdetails evidence for those cases rather than claiming the age-gated HTML was visible. The CSV links the relevant product records and extra evidence for special cases. Store status is an observation of listings, offers and notices, not a verified checkout in France, a claim of Boosteroid playability, or evidence of which launcher configuration Boosteroid actually uses.

All 28 matches below are Steam Game apps; edition packages, DLC, demo and festival IDs are not substituted. High confidence refers to storefront identity, not current availability or edition-specific entitlements. In particular, the *Sea of Thieves* AppID is shared across the documented annual offers: the current page can describe the 2026 edition, but does not establish access to a 2025 package. The CSV retains both original snapshot titles and current Steam titles.

## Per-entry results

| Boosteroid entry | AppID and evidence | Store status | Resolver |
| --- | --- | --- | --- |
| 3193 · Next Fest October 2026 (Steam) | [Steam event](https://partner.steamgames.com/doc/marketing/upcoming_events/nextfest/2026october) · [SteamDB calendar](https://steamdb.info/sales/history/) | event ended | not applicable |
| 2982 · Call of Duty®: Black Ops 6 (Steam) | [4384550 Steam](https://store.steampowered.com/app/4384550/) · [SteamDB](https://steamdb.info/app/4384550/) | purchasable | correct |
| 2196 · MindsEye (Steam) | [3265250 Steam](https://store.steampowered.com/app/3265250/) · [SteamDB](https://steamdb.info/app/3265250/) | purchasable | manual review |
| 1607 · Bellwright (Steam) | [1812450 Steam](https://store.steampowered.com/app/1812450/) · [SteamDB](https://steamdb.info/app/1812450/) | purchasable | correct |
| 1601 · No Rest for the Wicked (Steam) | [1371980 Steam](https://store.steampowered.com/app/1371980/) · [SteamDB](https://steamdb.info/app/1371980/) | purchasable | manual review |
| 1600 · Sky: Children of the Light (Steam) | [2325290 Steam](https://store.steampowered.com/app/2325290/) · [SteamDB](https://steamdb.info/app/2325290/) | free to play | correct |
| 1599 · Bendy: Secrets of the Machine (Steam) | [622630 Steam](https://store.steampowered.com/app/622630/) · [SteamDB](https://steamdb.info/app/622630/) | free to play | correct |
| 1484 · The Evil Within 2 (Steam) | [601430 Steam](https://store.steampowered.com/app/601430/) · [SteamDB](https://steamdb.info/app/601430/) | purchasable | correct |
| 1482 · Psychonauts 2 (Steam) | [607080 Steam](https://store.steampowered.com/app/607080/) · [SteamDB](https://steamdb.info/app/607080/) | purchasable | manual review |
| 1481 · Psychonauts (Steam) | [3830 Steam](https://store.steampowered.com/app/3830/) · [SteamDB](https://steamdb.info/app/3830/) | purchasable | correct |
| 1480 · Tell Me Why (Steam) | [1180660 Steam](https://store.steampowered.com/app/1180660/) · [SteamDB](https://steamdb.info/app/1180660/) | free first chapter paid full game | correct |
| 1349 · State of Decay: YOSE (Steam) | [329430 Steam](https://store.steampowered.com/app/329430/) · [SteamDB](https://steamdb.info/app/329430/) | purchasable | manual review |
| 1265 · Return to Castle Wolfenstein (Steam) | [9010 Steam](https://store.steampowered.com/app/9010/) · [SteamDB](https://steamdb.info/app/9010/) | purchasable | correct |
| 1256 · The Last Case of Benedict Fox (Steam) | [2023360 Steam](https://store.steampowered.com/app/2023360/) · [SteamDB](https://steamdb.info/app/2023360/) | purchasable | manual review |
| 1131 · As Dusk Falls (Steam) | [1341820 Steam](https://store.steampowered.com/app/1341820/) · [SteamDB](https://steamdb.info/app/1341820/) | purchasable | correct |
| 970 · For The King (Steam) | [527230 Steam](https://store.steampowered.com/app/527230/) · [SteamDB](https://steamdb.info/app/527230/) | purchasable | correct |
| 873 · Myth of Empires (Steam) | [1371580 Steam](https://store.steampowered.com/app/1371580/) · [SteamDB](https://steamdb.info/app/1371580/) | purchasable | correct |
| 721 · Forza Horizon 4 (Steam) | [1293830 Steam](https://store.steampowered.com/app/1293830/) · [SteamDB](https://steamdb.info/app/1293830/) | delisted | unresolved |
| 375 · Darkest Dungeon (Steam) | [262060 Steam](https://store.steampowered.com/app/262060/) · [SteamDB](https://steamdb.info/app/262060/) | purchasable | correct |
| 303 · Sea of Thieves: 2025 Edition (Steam) | [1172620 Steam](https://store.steampowered.com/app/1172620/) · [SteamDB](https://steamdb.info/app/1172620/) | purchasable current edition | unresolved |
| 168 · Assassin's Creed® III Remastered (Steam) | [911400 Steam](https://store.steampowered.com/app/911400/) · [SteamDB](https://steamdb.info/app/911400/) | purchasable | correct |
| 54 · Counter-Strike: Global Offensive (Steam) | [4465480 Steam](https://store.steampowered.com/app/4465480/) · [SteamDB](https://steamdb.info/app/4465480/) | unlisted free to play | unresolved |
| 937 · Middle-earth: Shadow of War (Steam) | [356190 Steam](https://store.steampowered.com/app/356190/) · [SteamDB](https://steamdb.info/app/356190/) | purchasable | manual review |
| 1628 · The Last of Us Part I (Steam) | [1888930 Steam](https://store.steampowered.com/app/1888930/) · [SteamDB](https://steamdb.info/app/1888930/) | purchasable | correct |
| 1150 · Assassin's Creed Valhalla (Steam) | [2208920 Steam](https://store.steampowered.com/app/2208920/) · [SteamDB](https://steamdb.info/app/2208920/) | purchasable | correct |
| 960 · Titanfall 2 (Steam) | [1237970 Steam](https://store.steampowered.com/app/1237970/) · [SteamDB](https://steamdb.info/app/1237970/) | purchasable | correct |
| 1393 · Far Cry 6 (Steam) | [2369390 Steam](https://store.steampowered.com/app/2369390/) · [SteamDB](https://steamdb.info/app/2369390/) | purchasable | manual review |
| 1007 · Sid Meier's Civilization V (Steam) | [8930 Steam](https://store.steampowered.com/app/8930/) · [SteamDB](https://steamdb.info/app/8930/) | purchasable | manual review |
| 753 · Battlefield V (Steam) | [1238810 Steam](https://store.steampowered.com/app/1238810/) · [SteamDB](https://steamdb.info/app/1238810/) | purchasable | correct |

### Unaccepted candidates and recommended follow-up

- **Company discrepancies (7):** MindsEye, No Rest for the Wicked, Psychonauts 2 and State of Decay: YOSE have publisher changes or divergent historical metadata. Shadow of War, Civilization V and Far Cry 6 have abbreviation, credit-granularity or company-name differences. Accepting any similar-looking company name would weaken the identity check. A small, independently reviewed company alias table can cover genuine naming equivalence; publisher transitions need separate evidence or an AppID mapping.
- **Edition difference (1 review, 1 search miss):** Benedict Fox surfaced with the Definitive Edition suffix and was held for review. The 2025 Sea of Thieves title did not surface a comparable candidate even though the base Steam AppID remains valid. Do not strip edition/year tokens before automatic acceptance. A retrieval-only broader query could surface candidates for review without relaxing acceptance.
- **Unlisted or delisted (2 search misses):** Forza Horizon 4 and standalone CS:GO are not discoverable by this run's search queries. Appdetails validates IDs but cannot discover one that the search never returned. Use reviewed persisted mappings or evaluate a separate authorized discovery source; do not scrape SteamDB as a resolver dependency.
- **Black Ops 6:** The live resolver found the dedicated Game app 4384550. A shared launcher, campaign DLC and a purchase package are different objects. No special-case lookup or reference answer was passed to the resolver.

## Algorithm and reproducibility

`tools/steam_appid_resolution_poc.py` is standalone Python 3, uses only the standard library, requires no API key, and does not import the production pipeline. It calls Steam Store `storesearch` and `appdetails` with `cc=fr&l=english`. These keyless Store endpoints are described by community documentation ([search](https://github.com/revadike/internalsteamwebapi/wiki/Search-Store), [appdetails](https://github.com/revadike/internalsteamwebapi/wiki/Get-App-Details)), not a stable published Valve contract. Actual responses were used for the benchmark.

1. Remove only trailing `(Steam)` from the source title. Normalize Unicode, case, punctuation, trademark marks, apostrophes, whitespace and ampersands deterministically. Keep numbers, Roman numerals, year, subtitle and edition/remaster terms. Try the original title and then normalized terms only if no exact normalized name appeared; deduplicate app IDs. The festival rule applies to the dated Next Fest title shape; it is not a general event classifier.
2. Reject discovery records not typed as apps. Validate exact-title candidates against appdetails: same returned numeric AppID, same normalized title, and type `game`. Explicit type/title/ID failures are hard rejections. An error or unsuccessful detail response is not proof of delisting.
3. Auto-accept only one surviving exact match, with at least one source developer/publisher overlap in the corresponding Steam field and no populated company conflicts. Ignore search rank as proof. Any competing non-rejected exact candidate blocks auto-acceptance; variants and company conflicts are review evidence only. If search supplies no comparable candidate, leave unresolved. Availability signals observed in appdetails are not used to establish identity.
4. Requests are serial with at least 0.4 seconds between starts, a 10-second per-request timeout, no automatic retries, and in-memory detail deduplication. No response payloads, headers or authentication are persisted; only reduced evidence and counters. The reference CSV is read solely for post-run scoring if supplied.

Run from repository root with a local copy of the exact snapshot and a new filename in the audit directory. The checked-in CSV is a reviewed research fixture, not a production input:

```powershell
$Audit = 'data/audits/steam-appid-recovery'
New-Item -ItemType Directory -Force -Path $Audit | Out-Null
python tools/steam_appid_resolution_poc.py 'PATH_TO_SNAPSHOT.csv' "$Audit/replay.json" --reference 'devdocs/research/steam-appid-resolution/verified-mappings.csv'
```

`live-run.json` is the sanitized evidence from the measured blind run (without the reference argument); it was scored afterward against the frozen CSV, comparing the accepted AppID per Boosteroid ID. Timing includes query waits and response processing, not manual research or output writing. The CSV persists verified mappings separately from Steam's metadata cache; a future implementation should key them by Boosteroid ID with provenance and revalidate conflicts if a record or direct upstream URL changes. Nothing in production consumes these files yet.

This is an in-sample benchmark on one dated list, not a guarantee of precision on unseen titles. Live search rankings, returned result limits, regional visibility, publisher strings and availability can change. Zero observed false matches among 17 accepts is not evidence that the rule is safe at catalogue scale. Before production adoption, measure on a held-out sample including ordinary matched titles, regional variants, known demos, playtests, renamed titles and deliberate near-misses.

Local checks were limited to parsing the proof of concept, normalization and mocked decision cases, exact cohort/title parity, AppID/URL consistency, and scoring the live output. No production extractor, enrichment job, cache, production CSV, browser acceptance check, or deployment was run or changed.
