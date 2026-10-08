# Steam appdetails collector

Run src-py/fetch_steam_appdetails.py directly; Python standard library only.

```powershell
python .\src-py\fetch_steam_appdetails.py --plan
python .\src-py\fetch_steam_appdetails.py -r 30
python .\src-py\fetch_steam_appdetails.py -r 30 -s 500 -n 100
```

Defaults: data/input/boosteroid-catalogue.csv -> data/cache/steam-appdetails/.
Input requires English headers. Platforms containing steam are selected.
-i overrides input; -o overrides cache/export directory. Paths specified by the
user are relative to the shell; defaults resolve relative to the project.

-s skips unique App IDs, zero-based. -n limits selected unique IDs, including
cached entries. Multiple CSV rows may share an App ID. --plan makes no requests
or writes. --appid-map accepts a JSON mapping of verified Boosteroid IDs to Steam IDs.

-r sets target request-start spacing, including network time; default 30/min,
maximum configured rate 90/min. -d selects post-response pause instead. No catch-up
bursts. Steam may enforce stricter quotas; the configured maximum is not an API guarantee.
HTTP 429 retries after 60 seconds, up to 10 attempts per ID. Other failures have
bounded retries. Successful responses are saved incrementally for safe resumption.

Requests use l=english and cc=fr. cache-locale.json guards the cache context.
Never point this collector at unmarked old French raw JSON. A different request
language requires a separate cache/recollection, not merely a new CSV header.

raw/<appid>.json retains full API responses. Collector output also includes a
manifest, progress, aggregate JSON, enriched source CSV and completion summary.
Partial runs use range suffixes so they do not replace the full export.
These are collection artifacts, not the curated 42-field CSVs.

Exit status can be nonzero for request errors or unresolved source IDs even when
other responses were saved. Read the completion summary; cache count is not the
same as API success count. API success=false responses remain visible in reports.
