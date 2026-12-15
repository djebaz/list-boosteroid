# Browser catalogue export

Source: src-js/export_boosteroid_catalogue.js. Run in Brave, not Node.js.

1. Open the logged-in cloud.boosteroid.com catalogue.
2. F12 > Sources > Snippets > New snippet; paste the saved source.
3. Run with Ctrl+Enter.
4. Change a catalogue filter WITHOUT reloading, to capture request context.
5. In Console: await exportBoosteroidCatalogue().
6. Confirm the download in Brave Downloads, then copy it to
   data/input/boosteroid-catalogue.csv.

Cancellation: cancelBoosteroidExport(). It is checked between requests;
an in-flight request or sleep may complete. Reloading clears snippet state.
Authentication stays in tab memory and is never logged or saved.

All platforms from Catalogue (1) and Install (5) are exported regardless of the
UI filter used to capture context. Pagination totals are checked before download.
Fanatical is a store listing, not a third collection. On 2026-10-08 all 241 of its
entries were verified present in the exported Catalogue; future changes are possible.

Output filename: boosteroid-catalogue-YYYY-MM-DD.csv, Paris date.
Browser duplicate suffixes such as (4) are normal. Headers are English; delimiter
is semicolon with UTF-8 BOM and compact | lists. Original game titles are preserved.
Accept-Language is English, but private API localization behavior is not guaranteed;
Boosteroid genres are used as returned. Current imported genre labels are English.

The script was reconstructed from this chat's actual extraction and syntax/mock
checked. No new end-to-end live run was performed for the project reorganization.
Boosteroid's private API or authentication can change. No Steam requests are made.

Launch platforms are fetched once per export from Boosteroid's platform lookup and resolved from each listing's platform IDs. The appended `launch_platforms` field is independent of the original paired `platforms` and `store_urls` fields. Unknown IDs or an unavailable lookup leave unresolved names blank; no purchase URL is inferred. Collection summaries distinguish missing links, resolved platform names and names resolved without links.
