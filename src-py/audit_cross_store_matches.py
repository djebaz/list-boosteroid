"""Audit cross-store Steam siblings offline; never publish or fetch metadata."""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
import re
from urllib.parse import urlsplit

from enrich_boosteroid_csv import FIELDS, has_steam
from generate_catalogue_html import FULL_NAME, STEAM_NAME, read_curated

ROOT = Path(__file__).resolve().parents[1]
SUFFIX = re.compile(r'\s*\((?:xbox|epic(?: games)?|gog|ea(?: app)?|ubisoft(?: connect)?|battle\.?net|steam|origin)\)\s*$', re.I)
VARIANT = re.compile(r'\b(?:demo|beta|alpha|playtest|test|preview|trial|dlc|soundtrack|edition|remaster(?:ed)?|remake|bundle|pack|upgrade|expansion|prologue|chapter)\b', re.I)
STEAM_PATH = re.compile(r'^/(?:agecheck/)?app/([1-9][0-9]*)(?:/|$)')
SAFE_COVER_HOSTS = {'shared.akamai.steamstatic.com', 'shared.fastly.steamstatic.com',
                    'cdn.akamai.steamstatic.com', 'cdn.cloudflare.steamstatic.com',
                    'cdn.fastly.steamstatic.com', 'steamcdn-a.akamaihd.net'}
COPY_FIELDS = ('short_description', 'long_description', 'cover_image')
IDENTITY_FIELDS = ('id', 'title', 'platforms', 'store_urls', 'developer', 'publisher', 'collection')
REQUIRED = set(IDENTITY_FIELDS)
UNKNOWN = {'', 'unknown', 'n/a', 'none', '-'}


def normalize_title(title):
    """Remove only a recognized trailing storefront suffix; preserve variants."""
    return SUFFIX.sub('', title.strip()).strip().casefold()


def companies(value):
    """Normalize pipe-separated company names without fuzzy matching."""
    return {name.strip().casefold() for name in value.split('|')} - UNKNOWN


def fingerprint(target, donor, appid):
    """Bind review decisions to exact source identities and donor App ID."""
    values = [[row[k] for k in IDENTITY_FIELDS] for row in (target, donor)]
    return hashlib.sha256(json.dumps([values, appid], ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def source_rows(path):
    """Read the legacy source schema without altering or exporting its values."""
    rows = {}
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle, delimiter=';', strict=True)
        if not REQUIRED <= set(reader.fieldnames or []):
            raise ValueError('Missing source identity fields')
        for row in reader:
            key = row['id']
            if (None in row or None in row.values() or not key.isascii() or
                    not key.isdecimal() or int(key) <= 0 or str(int(key)) != key or
                    key in rows or not row['title'].strip()):
                raise ValueError('Malformed or duplicate source identity')
            rows[key] = row
    if not rows:
        raise ValueError('Empty source')
    return rows


def steam_appids(row):
    """Extract IDs only from actual Steam store links."""
    ids = set()
    for url in row['store_urls'].split('|'):
        try:
            parsed = urlsplit(url.strip())
            if (parsed.scheme in ('http', 'https') and
                    parsed.hostname == 'store.steampowered.com' and
                    parsed.username is None and parsed.password is None):
                match = STEAM_PATH.match(parsed.path)
                if match:
                    ids.add(match.group(1))
        except ValueError:
            continue
    return ids


def safe_cover(url, appid):
    """Accept only known HTTPS Steam header URLs for the exact donor app."""
    try:
        p = urlsplit(url)
        return (p.scheme == 'https' and p.hostname in SAFE_COVER_HOSTS and
                p.username is None and p.password is None and p.port is None and
                not p.fragment and
                bool(re.fullmatch(r'/(?:store_item_assets/)?steam/apps/' +
                                  re.escape(appid) + r'/(?:[a-fA-F0-9]+/)?header\.(?:jpg|jpeg|png)', p.path)) and
                bool(re.fullmatch(r'(?:t=[0-9]+)?', p.query)))
    except ValueError:
        return False


def check_snapshot(source, full, steam):
    """Reject stale/misaligned source and curated snapshots."""
    if set(source) != set(full) or set(steam) != {
            key for key, row in source.items() if has_steam(row['platforms'])}:
        raise ValueError('Source, full and Steam subset IDs differ')
    for key, row in source.items():
        record = full[key]
        if (row['title'] != record['title'] or
                row['collection'] != record['boosteroid_collection'] or
                (key in steam and steam[key] != record)):
            raise ValueError('Source and curated identity or subset differ')


def candidate(target, donor, curated):
    """Explain a candidate; no automatic title-based approval."""
    appid = curated['steam_appid']
    reasons = []
    if VARIANT.search(normalize_title(target['title'])) or VARIANT.search(normalize_title(donor['title'])):
        reasons.append('variant_requires_separate_review')
    if (curated['api_status'] != 'ok' or curated['content_type'] != 'game' or
            not appid or steam_appids(donor) != {appid}):
        reasons.append('unverified_cached_game')
    agreed = []
    for field in ('developer', 'publisher'):
        a, b = companies(target[field]), companies(donor[field])
        if a and b:
            if a == b:
                agreed.append(field)
            else:
                reasons.append('conflicting_' + field)
    if not agreed:
        reasons.append('no_company_corroboration')
    fields = [k for k in COPY_FIELDS if curated[k] and
              (k != 'cover_image' or safe_cover(curated[k], appid))]
    return {'donor_id': donor['id'], 'appid': appid, 'title': donor['title'],
            'fingerprint': fingerprint(target, donor, appid),
            'corroborating_fields': agreed, 'reasons': reasons,
            'available_fields': fields}


def audit(source, full, steam):
    """Return one deterministic private review record for each non-Steam row."""
    check_snapshot(source, full, steam)
    index = defaultdict(list)
    for key in sorted(steam, key=int):
        index[normalize_title(source[key]['title'])].append(key)
    records = []
    for key in sorted(set(source) - set(steam), key=int):
        target = source[key]
        matches = [candidate(target, source[donor], steam[donor])
                   for donor in index[normalize_title(target['title'])]]
        eligible = [m for m in matches if not m['reasons'] and m['available_fields']]
        # Multiple catalogue siblings are deliberately not auto-resolved, even
        # when they point to the same Steam App ID.
        status = ('unmatched' if not matches else 'ambiguous' if len(matches) > 1
                  else 'reviewable' if eligible else 'insufficient_evidence')
        records.append({'target_id': key, 'title': target['title'],
                        'platforms': target['platforms'], 'status': status,
                        'candidates': matches})
    return records


def apply_review(records, full, review):
    """Apply explicit, current, field-scoped approvals to private copies only."""
    if not isinstance(review, dict) or set(review) != {'version', 'approved', 'denied'} or review['version'] != 1:
        raise ValueError('Invalid review schema')
    if not isinstance(review['approved'], list) or not isinstance(review['denied'], list):
        raise ValueError('Expected approved and denied lists')
    index = {r['target_id']: r for r in records}
    denied = review['denied']
    if (any(not isinstance(k, str) or k not in index for k in denied) or
            len(set(denied)) != len(denied)):
        raise ValueError('Invalid denied target IDs')
    result = {k: dict(v) for k, v in full.items()}
    applied = []
    seen = set(denied)
    for decision in review['approved']:
        if not isinstance(decision, dict) or set(decision) != {
                'target_id', 'donor_id', 'fingerprint', 'fields', 'evidence', 'permission'}:
            raise ValueError('Invalid approval schema')
        key = decision['target_id']
        if not isinstance(key, str) or key in seen or key not in index:
            raise ValueError('Duplicate, denied or unknown target')
        seen.add(key)
        record = index[key]
        if record['status'] != 'reviewable':
            raise ValueError('Target is not an unambiguous reviewable match')
        match = record['candidates'][0]
        if (decision['donor_id'] != match['donor_id'] or
                decision['fingerprint'] != match['fingerprint']):
            raise ValueError('Stale or mismatched approval')
        if any(not isinstance(decision[k], str) or not decision[k].strip()
               for k in ('evidence', 'permission')):
            raise ValueError('Document identity evidence and permission before copying')
        fields = decision['fields']
        if (not isinstance(fields, list) or not fields or
                any(not isinstance(k, str) or k not in match['available_fields'] for k in fields) or
                len(set(fields)) != len(fields)):
            raise ValueError('Invalid or unavailable approved fields')
        copied = []
        for field in COPY_FIELDS:
            if field in fields and not result[key][field]:
                result[key][field] = full[match['donor_id']][field]
                copied.append(field)
        applied.append({'target_id': key, 'donor_id': match['donor_id'],
                        'appid': match['appid'], 'copied_fields': copied})
    return result, applied


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--curated-dir', type=Path, required=True)
    parser.add_argument('--report-dir', type=Path, default=ROOT / 'data/audits/cross-store')
    parser.add_argument('--review', type=Path, help='Explicit reviewed approvals; optional private preview')
    args = parser.parse_args()
    try:
        source = source_rows(args.source)
        full = read_curated(args.curated_dir / FULL_NAME)
        steam = read_curated(args.curated_dir / STEAM_NAME)
        records = audit(source, full, steam)
        counts = dict(sorted(Counter(r['status'] for r in records).items()))
        report = {'version': 1, 'non_steam_rows': len(records),
                  'candidate_rows': sum(bool(r['candidates']) for r in records),
                  'statuses': counts, 'records': records}
        preview = None
        if args.review:
            preview, report['applied'] = apply_review(
                records, full, json.loads(args.review.read_text(encoding='utf-8-sig')))
        # Never overwrite canonical files or previous reports. Preview filenames
        # deliberately differ from the production generator input names.
        args.report_dir.mkdir(parents=True, exist_ok=False)
        (args.report_dir / 'match-report.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        if preview is not None:
            with (args.report_dir / 'cross-store-preview.csv').open(
                    'x', encoding='utf-8-sig', newline='') as handle:
                writer = csv.DictWriter(handle, fieldnames=FIELDS, delimiter=';')
                writer.writeheader()
                writer.writerows(preview.values())
        print(json.dumps({k: v for k, v in report.items() if k != 'records'}, indent=2))
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(1, f'Error: {exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
