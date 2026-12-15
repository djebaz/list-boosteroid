"""Batched English Steam community tags, France context, resumable local cache."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = 'https://api.steampowered.com/'
TOP = 20


def save(path, value):
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def request(method, params):
    url = BASE + method + '/v1/?' + urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'BoosteroidTagsExport/1.0'})
            with urllib.request.urlopen(req, timeout=45) as response:
                data = json.load(response)
            if not isinstance(data, dict) or not isinstance(data.get('response'), dict):
                raise ValueError('Invalid Steam tags response')
            return data['response']
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            if getattr(exc, 'code', None) in (400, 413, 414):
                raise
            if attempt == 2:
                raise ValueError(f'Steam tags request failed: {exc}') from exc
            wait = 60 if getattr(exc, 'code', None) in (429, 503) else 5 * (attempt + 1)
            print(json.dumps({'event': 'tags_retry', 'wait_seconds': wait}), flush=True)
            time.sleep(wait)


def fetch_batch(ids):
    payload = {'ids': [{'appid': int(a)} for a in ids],
               'context': {'language': 'english', 'country_code': 'FR'},
               'data_request': {'include_tag_count': TOP}}
    try:
        data = request('IStoreBrowseService/GetItems', {'input_json': json.dumps(payload)})
    except urllib.error.HTTPError as exc:
        if exc.code not in (400, 413, 414) or len(ids) < 2:
            raise ValueError(f'Steam tags batch failed: {exc}') from exc
        mid = len(ids) // 2
        time.sleep(0.3)
        first = fetch_batch(ids[:mid])
        time.sleep(0.3)
        return first + fetch_batch(ids[mid:])
    items = data.get('store_items')
    if not isinstance(items, list):
        raise ValueError('Steam tags response is missing store_items; not caching empty results')
    return items


def collect_user_tags(appids, folder, batch=100, *, cached_only=False):
    """Return {appid: (pipe names, pipe weights)}. Cache only validated items."""
    folder = Path(folder)
    if cached_only and not folder.exists():
        return {}
    folder.mkdir(parents=True, exist_ok=True)
    context = {'language': 'english', 'country': 'FR', 'top': TOP, 'version': 1}
    marker = folder / 'context.json'
    if marker.exists():
        if json.loads(marker.read_text(encoding='utf-8-sig')) != context:
            raise ValueError('Tags cache locale/format mismatch; select a new --tags-cache folder')
    elif any(folder.glob('*.json')):
        raise ValueError('Unmarked tags cache; select a new --tags-cache folder')
    elif not cached_only:
        save(marker, context)
    ids = list(dict.fromkeys(str(a) for a in appids))
    if any(not a.isdigit() or int(a) <= 0 for a in ids) or not 1 <= batch <= 100:
        raise ValueError('Tags require numeric App IDs and batch size 1..100')
    result = {}
    for a in ids:
        path = folder / (a + '.json')
        if path.exists():
            item = json.loads(path.read_text(encoding='utf-8-sig'))
            if item.get('appid') != a or not isinstance(item.get('pairs'), list):
                raise ValueError(f'Invalid tags cache for App ID {a}')
            pairs = item['pairs']
            result[a] = ('|'.join(p[0] for p in pairs), '|'.join(str(p[1]) for p in pairs))
    todo = [a for a in ids if a not in result]
    to_fetch = 0 if cached_only else len(todo)
    print(json.dumps({'event': 'tags_selection', 'appids': len(ids), 'cached': len(result),
                      'to_fetch': to_fetch, 'batches': (to_fetch+batch-1)//batch}), flush=True)
    if not todo or cached_only:
        return result
    names_file = folder / 'tag_names.json'
    if names_file.exists():
        names = json.loads(names_file.read_text(encoding='utf-8-sig'))
    else:
        entries = request('IStoreService/GetTagList', {'language': 'english'}).get('tags')
        if not isinstance(entries, list) or not entries:
            raise ValueError('Steam returned no English tag dictionary')
        names = {str(t['tagid']): t['name'].strip() for t in entries}
        save(names_file, names)
    missing = []
    for start in range(0, len(todo), batch):
        time.sleep(0.3)
        chunk = todo[start:start+batch]
        returned = set()
        for item in fetch_batch(chunk):
            a = str(item.get('appid') or item.get('id') or '')
            if a not in chunk or item.get('success') != 1:
                continue
            tags = item.get('tags', [])
            if not isinstance(tags, list):
                raise ValueError(f'Invalid tags array for {a}')
            pairs = []
            for tag in tags:
                name = names.get(str(tag['tagid']))
                weight = tag.get('weight', 0)
                if not name or '|' in name or not isinstance(weight, int) or weight < 0:
                    raise ValueError(f'Invalid or unmapped tag for {a}; no invented labels')
                pairs.append([name.strip(), weight])
            pairs.sort(key=lambda p: -p[1])
            save(folder / (a + '.json'), {'appid': a, 'pairs': pairs,
                 'checked_at': datetime.now(timezone.utc).isoformat()})
            result[a] = ('|'.join(p[0] for p in pairs), '|'.join(str(p[1]) for p in pairs))
            returned.add(a)
        missing.extend(a for a in chunk if a not in returned)
        print(json.dumps({'event': 'tags_progress', 'processed': min(start+batch,len(todo)),
                          'total': len(todo), 'not_returned': len(missing)}), flush=True)
    print(json.dumps({'event': 'tags_complete', 'with_tags': sum(bool(v[0]) for v in result.values()),
                      'not_returned_appids': missing}), flush=True)
    return result

