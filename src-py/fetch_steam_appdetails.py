import argparse
import csv
import hashlib
import json
import math
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from steam_playtests import discover_playtests


def now():
    return datetime.now(timezone.utc).isoformat()


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8', newline='\n')
    temporary.replace(path)


def pace_request_starts(interval, previous_start):
    """Space actual request starts; never catch up with a burst after a delay."""
    if previous_start is not None:
        remaining = interval - (time.monotonic() - previous_start)
        if remaining > 0:
            time.sleep(remaining)
    return time.monotonic()

def main():
    parser = argparse.ArgumentParser(description='Export complete Steam appdetails JSON for Steam rows in a Boosteroid CSV. Resumable; no external packages required.')
    parser.add_argument('-i', '--input', type=Path, default=Path(__file__).resolve().parents[1] / 'data' / 'input' / 'boosteroid-catalogue.csv')
    parser.add_argument('-o', '--output', type=Path, default=Path(__file__).resolve().parents[1] / 'data' / 'cache' / 'steam-appdetails', help='Output folder (default: data/cache/steam-appdetails; English text, France pricing).')
    pace = parser.add_mutually_exclusive_group()
    pace.add_argument('-r', '--rate', type=float, help='Target request-start rate per minute, including response time (default: 30; max: 90). Slow responses and retry cooldowns can reduce throughput.')
    pace.add_argument('-d', '--delay', type=float, help='Minimum pause in seconds after each request (alternative to -r; min: 0.666667).')
    parser.add_argument('-n', '--limit', type=int, help='Process at most N source App IDs, including cached IDs. Verified playtest and parent IDs can be added.')
    parser.add_argument('-s', '--skip', type=int, default=0, help='Skip the first N unique App IDs in CSV order (default: 0).')
    parser.add_argument('--plan', action='store_true', help='Print the selected range without HTTP requests or writing exports.')
    parser.add_argument('--appid-map', type=Path, help='Optional JSON object mapping Boosteroid IDs to verified Steam app IDs for missing store links.')
    args = parser.parse_args()
    if args.rate is not None:
        if not math.isfinite(args.rate) or not 0 < args.rate <= 90:
            parser.error('-r must be greater than 0 and at most 90 requests/minute.')
        args.delay = 60.0 / args.rate
    elif args.delay is None:
        args.rate = 30.0
        args.delay = 60.0 / args.rate
    if not math.isfinite(args.delay) or args.delay < 60.0 / 90.0:
        parser.error('-d must be at least 60/90 seconds (90 requests/minute).')
    if args.skip < 0 or (args.limit is not None and args.limit < 1):
        parser.error('-s must be nonnegative and -n must be positive.')
    output = args.output
    raw_dir = output / 'raw'
    # Cache locale must be explicit: appdetails does not embed its request locale.
    locale_path = output / 'cache-locale.json'
    expected_locale = {'language': 'english', 'country': 'fr'}
    if locale_path.exists():
        if json.loads(locale_path.read_text(encoding='utf-8-sig')) != expected_locale:
            parser.error('Output cache locale differs; use a new folder with -o.')
    elif raw_dir.exists() and any(raw_dir.glob('*.json')):
        parser.error('Existing cache has no English/France locale marker; use a new folder with -o. French cache cannot be reused.')
    with args.input.open(encoding='utf-8-sig', newline='') as handle:
        rows = [r for r in csv.DictReader(handle, delimiter=';') if 'steam' in (r['platforms'] or '').lower()]
    if not rows:
        parser.error('No rows with platforms=steam found in the source CSV.')
    # Never guess Steam IDs from titles. Missing links are reported in summary.json.
    resolved = {}
    if args.appid_map:
        supplied = json.loads(args.appid_map.read_text(encoding='utf-8-sig'))
        if not isinstance(supplied, dict) or any(not str(value).isdigit() for value in supplied.values()):
            parser.error('--appid-map must contain a JSON object of Boosteroid IDs to numeric Steam app IDs.')
        resolved = {str(key): str(value) for key, value in supplied.items()}
    for row in rows:
        match = re.search(r'store\.steampowered\.com/(?:agecheck/)?app/(\d+)', row['store_urls'])
        row['steam_appid_requested'] = match.group(1) if match else resolved.get(row['id'], '')
        row['steam_id_source'] = 'source_csv_url' if match else ('user_appid_map' if row['id'] in resolved else 'unresolved')
    source_rows = rows
    all_appids = list(dict.fromkeys(row['steam_appid_requested'] for row in rows if row['steam_appid_requested']))
    appids = all_appids[args.skip:None if args.limit is None else args.skip + args.limit]
    partial = args.skip != 0 or args.limit is not None
    selected = set(appids)
    rows = [r for r in source_rows if r['steam_appid_requested'] in selected or (not partial and not r['steam_appid_requested'])]
    selection = {'source_steam_rows': len(source_rows), 'source_unique_appids': len(all_appids), 'selected_rows': len(rows), 'selected_appids': len(appids), 'skip': args.skip, 'limit': args.limit, 'partial': partial, 'delay_seconds': args.delay, 'pacing_mode': 'request_start_interval' if args.rate is not None else 'pause_after_response', 'target_requests_per_minute': args.rate, 'cached_selected_appids': sum((raw_dir / (appid + '.json')).exists() for appid in appids), 'missing_appids_in_source': [{'boosteroid_id': r['id'], 'title': r['title']} for r in source_rows if not r['steam_appid_requested']]}
    print(json.dumps({'event': 'selection', **selection}, ensure_ascii=False), flush=True)
    if args.plan:
        return 0
    if not rows:
        parser.error('The selected range is empty; reduce -s.')
    raw_dir.mkdir(parents=True, exist_ok=True)
    write_json(locale_path, expected_locale)
    # Separate partial exports so they never replace the full catalogue export.
    suffix = f'-s{args.skip}-n{args.limit if args.limit is not None else "all"}' if partial else ''
    playtest_ids = discover_playtests(rows, args.delay)
    related_appids = {match[key] for match in playtest_ids.values()
                      for key in ('appid', 'parent_appid')}
    extra_playtests = sorted(related_appids - selected)
    appids += extra_playtests
    if playtest_ids:
        print(json.dumps({'event': 'playtests_resolved', 'rows': len(playtest_ids),
                          'additional_appids': len(extra_playtests)}), flush=True)
    write_json(output / ('input-manifest' + suffix + '.json'), {'input': str(args.input), 'input_sha256': hashlib.sha256(args.input.read_bytes()).hexdigest(), 'steam_rows': len(rows), 'unique_appids': len(appids), 'country': 'fr', 'language': 'english', 'id_lookups': resolved, 'playtest_ids': playtest_ids, 'started_at': now(), 'selection': selection, 'delay_seconds': args.delay})
    results = {}
    errors = {}
    started = time.monotonic()
    last_started = time.monotonic() if playtest_ids else None
    last_finished = last_started or 0.0
    print(json.dumps({'event': 'started', 'rows': len(rows), 'unique_appids': len(appids), 'output': str(output)}), flush=True)
    for index, appid in enumerate(appids, 1):
        target = raw_dir / (appid + '.json')
        if target.exists():
            try:
                payload = json.loads(target.read_text(encoding='utf-8-sig'))
                if isinstance(payload.get(appid, {}).get('success'), bool):
                    results[appid] = payload[appid]
                    if index % 25 == 0:
                        print(json.dumps({'event': 'progress', 'done': index, 'total': len(appids), 'cached': True}), flush=True)
                    continue
            except (ValueError, AttributeError):
                pass
        url = f'https://store.steampowered.com/api/appdetails?appids={appid}&cc=fr&l=english'
        non_rate_errors = 0
        optional = appid not in selected
        attempts = 1 if optional else 10
        for attempt in range(1, attempts + 1):
            if args.rate is not None:
                last_started = pace_request_starts(args.delay, last_started)
            else:
                time.sleep(max(0.0, args.delay - (time.monotonic() - last_finished)))
            try:
                request = urllib.request.Request(url, headers={'User-Agent': 'BoosteroidSteamMetadataExport/1.0 (local personal data export)', 'Accept': 'application/json'})
                with urllib.request.urlopen(request, timeout=40) as response:
                    raw = response.read()
                payload = json.loads(raw.decode('utf-8-sig'))
                if not isinstance(payload, dict) or not isinstance(payload.get(appid, {}).get('success'), bool):
                    raise ValueError('Unexpected response shape')
                temporary = target.with_suffix('.json.tmp')
                temporary.write_bytes(raw)
                temporary.replace(target)
                results[appid] = payload[appid]
                last_finished = time.monotonic()
                break
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
                last_finished = time.monotonic()
                status = getattr(exc, 'code', None)
                error = {'appid': appid, 'url': url, 'attempt': attempt, 'http_status': status, 'error': str(exc), 'at': now()}
                with (output / 'request-errors.jsonl').open('a', encoding='utf-8') as handle:
                    handle.write(json.dumps(error, ensure_ascii=False) + '\n')
                if optional:
                    print(json.dumps({'event': 'playtest_metadata_unavailable', 'appid': appid}), flush=True)
                    break
                if status != 429:
                    non_rate_errors += 1
                if non_rate_errors >= 3 or attempt == attempts:
                    errors[appid] = error
                    break
                wait = 60 if status == 429 else min(60, 5 * (2 ** (non_rate_errors - 1)))
                print(json.dumps({'event': 'retry', 'appid': appid, 'http_status': status, 'wait_seconds': wait}), flush=True)
                time.sleep(wait)
        if index % 25 == 0 or index == len(appids):
            progress = {'event': 'progress', 'done': index, 'total': len(appids), 'success': sum(v.get('success') is True for v in results.values()), 'api_unavailable': sum(v.get('success') is False for v in results.values()), 'request_errors': len(errors), 'elapsed_seconds': round(time.monotonic() - started)}
            write_json(output / ('progress' + suffix + '.json'), progress)
            print(json.dumps(progress), flush=True)
    write_json(output / ('steam-appdetails' + suffix + '.json'), results)
    columns = list(rows[0]) + ['steam_api_status', 'steam_appid_returned', 'steam_name', 'steam_type', 'steam_is_free', 'steam_genres', 'steam_categories', 'steam_price_currency', 'steam_price_final', 'steam_price_formatted', 'steam_release_date', 'steam_raw_file']
    with (output / ('boosteroid-steam-enriched' + suffix + '.csv')).open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, delimiter=';', lineterminator='\n')
        writer.writeheader()
        for row in rows:
            playtest = playtest_ids.get(row['id'])
            if playtest:
                row['steam_appid_requested'] = playtest['appid']
                row['steam_id_source'] = 'steam_playtest'
            appid = row['steam_appid_requested']
            result = results.get(appid, {})
            data = result.get('data') or {}
            price = data.get('price_overview') or {}
            row.update({'steam_api_status': 'ok' if result.get('success') is True else ('api_success_false' if result.get('success') is False else ('request_error' if appid else 'missing_appid')), 'steam_appid_returned': data.get('steam_appid', ''), 'steam_name': data.get('name', ''), 'steam_type': data.get('type', ''), 'steam_is_free': data.get('is_free', ''), 'steam_genres': '|'.join(g.get('description', '') for g in data.get('genres', [])), 'steam_categories': '|'.join(c.get('description', '') for c in data.get('categories', [])), 'steam_price_currency': price.get('currency', ''), 'steam_price_final': price.get('final', ''), 'steam_price_formatted': price.get('final_formatted', ''), 'steam_release_date': (data.get('release_date') or {}).get('date', ''), 'steam_raw_file': ('raw/' + appid + '.json') if appid in results else ''})
            writer.writerow({key: value.replace('\r\n', '\n').replace('\r', '\n')
                             if isinstance(value, str) else value for key, value in row.items()})
    summary = {'selection': selection, 'finished_at': now(), 'steam_rows': len(rows), 'unique_appids': len(appids), 'responses_saved': len(results), 'success': sum(v.get('success') is True for v in results.values()), 'api_success_false': [k for k, v in results.items() if v.get('success') is False], 'request_errors': errors, 'missing_appids': [r['id'] for r in rows if not r['steam_appid_requested']], 'row_status_counts': dict(Counter(r['steam_api_status'] for r in rows)), 'elapsed_seconds': round(time.monotonic() - started), 'country': 'fr', 'language': 'english'}
    write_json(output / ('summary' + suffix + '.json'), summary)
    print(json.dumps({'event': 'complete', **summary}, ensure_ascii=False), flush=True)
    return 1 if errors or summary['missing_appids'] else 0


if __name__ == '__main__':
    raise SystemExit(main())








