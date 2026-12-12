"""Resolve explicitly named entries through Steam's declared playtest relationships."""

import hashlib
import json
import re
import time
import urllib.parse
import urllib.request


PLAYTEST_SUFFIX = re.compile(
    r'\b(?:playtest|beta\s+test|(?:open|closed)\s+beta)\s*[)\]]*\s*$', re.I)


def playtest_name(value):
    return ' '.join(value.casefold().split()) if isinstance(value, str) else ''


def related_appid(value):
    return str(value) if type(value) is int and value > 0 else ''


def playtest_children(item):
    return {appid for entry in (item.get('related_items') or {}).get('playtests', [])
            if (appid := related_appid(entry.get('appid')))}


def discover_playtests(rows, delay):
    candidates = [row for row in rows
                  if row['steam_appid_requested'] and PLAYTEST_SUFFIX.search(row['title'])]
    items = {}
    last_start = None

    def lookup(ids):
        nonlocal last_start
        pending = sorted(set(ids) - items.keys() - {''})
        for offset in range(0, len(pending), 20):
            payload = {
                'ids': [{'appid': int(appid)} for appid in pending[offset:offset + 20]],
                'context': {'language': 'english', 'country_code': 'FR'},
                'data_request': {'include_related_items': True},
            }
            params = urllib.parse.urlencode({'input_json': json.dumps(payload)})
            url = 'https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?' + params
            if last_start is not None:
                time.sleep(max(0, delay - (time.monotonic() - last_start)))
            last_start = time.monotonic()
            with urllib.request.urlopen(url, timeout=8) as response:
                for item in json.load(response)['response'].get('store_items', []):
                    appid = related_appid(item.get('appid'))
                    if appid and item.get('success') == 1:
                        items[appid] = item

    parents = {row['steam_appid_requested'] for row in candidates}
    try:
        lookup(parents)
        related = set()
        for item in items.values():
            related.update(playtest_children(item))
            related.add(related_appid((item.get('related_items') or {}).get('parent_appid')))
        lookup(related)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        # Discovery is optional. The curator still rejects unsafe parent metadata.
        print(json.dumps({'event': 'playtest_discovery_unavailable', 'error': type(exc).__name__}),
              flush=True)
        return {}

    resolved = {}
    for row in candidates:
        source_appid = row['steam_appid_requested']
        item = items.get(source_appid, {})
        children = playtest_children(item)
        parent = related_appid((item.get('related_items') or {}).get('parent_appid'))
        if source_appid in playtest_children(items.get(parent, {})):
            children.add(source_appid)
        title = playtest_name(row['title'])
        matches = [appid for appid in children if playtest_name(items.get(appid, {}).get('name')) == title]
        if len(matches) == 1:
            appid = matches[0]
            resolved[row['id']] = {'source_appid': source_appid, 'appid': appid,
                                   'parent_appid': parent if appid == source_appid else source_appid}
    return resolved


def read_playtest_ids(folder, input_path):
    """Reuse only results from a full collector run of this exact source CSV."""
    manifest = folder.parent / 'input-manifest.json'
    if not manifest.is_file():
        return {}
    try:
        with manifest.open(encoding='utf-8-sig') as handle:
            data = json.load(handle)
        if data.get('input_sha256') == hashlib.sha256(input_path.read_bytes()).hexdigest():
            return {key: value for key, value in (data.get('playtest_ids') or {}).items()
                    if isinstance(value, dict)}
    except (OSError, ValueError, AttributeError):
        pass
    return {}
