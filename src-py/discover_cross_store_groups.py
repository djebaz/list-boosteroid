"""Discover cross-store groups and ranked review candidates offline, not approvals."""
import argparse
import csv
import json
import re
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from audit_cross_store_matches import (
    check_snapshot, companies, fingerprint, source_rows, steam_appids, VARIANT,
)
from generate_catalogue_html import FULL_NAME, STEAM_NAME, read_curated

SUFFIX = re.compile(r'\s*[([](?:xbox|steam|epic(?: games(?: store)?)?|gog|ea(?: app)?|origin|ubisoft(?: connect)?|uplay|battle\.?net|rockstar(?: games)?|microsoft store|windows store|fanatical|wargaming(?:net)?)[)\]]\s*$', re.I)
ARTICLES = {'the', 'a', 'an'}
EDITABLE = ('manual_decision', 'manual_confidence', 'issue_type', 'review_notes', 'suggested_steam_appid')
BASE = ('target_id', 'target_title', 'target_collection', 'target_platforms', 'target_boosteroid_url', 'target_store_urls', 'target_developer', 'target_publisher', 'donor_id', 'donor_title', 'donor_collection', 'donor_boosteroid_url', 'donor_steam_appid', 'donor_steam_url', 'donor_developer', 'donor_publisher', 'steam_cached_developer', 'steam_cached_publisher', 'steam_content_type', 'steam_api_status', 'audit_status', 'automatic_confidence', 'corroborating_fields', 'audit_reasons', 'available_fields', 'fingerprint', *EDITABLE)
EXTRA = ('match_strategy', 'title_similarity', 'candidate_rank', 'candidate_count', 'group_ids', 'group_size')


def normalized(title):
    """Preserve edition words and numbers; ignore typography and store suffixes."""
    title = title.translate(str.maketrans('', '', '™®©℠'))
    title = SUFFIX.sub('', title.strip())
    title = unicodedata.normalize('NFKC', title).casefold()
    return ' '.join(re.findall(r'[^\W_]+', title, re.UNICODE))


def first_word(title):
    return next((word for word in normalized(title).split() if word not in ARTICLES), '')


# Limit Roman recognition to canonical standalone sequel numerals I–XXXIX.
ROMANS = {
    'X' * tens + units: tens * 10 + value
    for tens in range(4)
    for value, units in enumerate(('', 'I', 'II', 'III', 'IV', 'V',
                                   'VI', 'VII', 'VIII', 'IX'))
    if tens or value
}
NUMERIC_CONFLICT = 'numeric_conflict'


def title_numbers(title):
    """Extract explicit title years and sequel numbers; missing values are unknown."""
    title = SUFFIX.sub('', title.translate(str.maketrans('', '', '™®©℠')).strip())
    tokens = re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', title), re.UNICODE)
    years, numbers = [], []
    for token in tokens:
        if token.isascii() and token.isdecimal() and len(token) <= 8:
            value = int(token)
            if len(token) == 4 and 1900 <= value <= 2099:
                years.append(value)
            else:
                numbers.append(value)
        elif token.upper() in ROMANS and (len(token) > 1 or token.isupper()):
            numbers.append(ROMANS[token.upper()])
    return years, numbers


def numeric_conflicts(left, right):
    """Reject explicit differing aligned numbers only, never infer absent ones."""
    a, b = title_numbers(left), title_numbers(right)
    labels = ('conflicting_title_years', 'conflicting_title_numbers')
    return [label for x, y, label in zip(a, b, labels)
            if x and y and len(x) == len(y) and x != y]


def effective_decision(row):
    """Automatic rejection takes precedence without erasing owner evidence."""
    return 'different_game' if row['audit_status'] == NUMERIC_CONFLICT else row['manual_decision']


def pair_key(row):
    return row['target_id'], row['donor_id'], row['fingerprint']


def read_review(path):
    if path is None:
        return []
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle, delimiter=';', strict=True)
        if not set(BASE) <= set(reader.fieldnames or []):
            raise ValueError('Missing review columns')
        rows = list(reader)
    if any(None in r or None in r.values() for r in rows) or len({pair_key(r) for r in rows}) != len(rows):
        raise ValueError('Malformed or duplicate review pair')
    return rows


def discover(source, full, steam, previous=()):
    """Return all candidate pairs and proposed groups; never auto-approve."""
    check_snapshot(source, full, steam)
    groups, donors, words = defaultdict(list), defaultdict(list), defaultdict(list)
    for key in sorted(source, key=int):
        title = normalized(source[key]['title'])
        if title:
            groups[title].append(key)
            if key in steam:
                donors[title].append(key)
        word = first_word(source[key]['title'])
        if key in steam and word:
            words[word].append(key)
    old = {pair_key(r): r for r in previous}
    legacy = defaultdict(list)
    for row in previous:
        if row['donor_id'] and row.get('match_strategy', 'existing') != 'first_word':
            legacy[row['target_id']].append(row['donor_id'])
    output, transferred = [], set()
    for key in sorted(set(source) - set(steam), key=int):
        target = source[key]
        title = normalized(target['title'])
        exact = set(donors.get(title, []))
        retained = {d for d in legacy[key] if d in steam and
                    (key, d, fingerprint(target, source[d], steam[d]['steam_appid'])) in old}
        proposed = exact | retained
        broad = not proposed
        if broad:
            proposed = set(words.get(first_word(target['title']), []))
        # Keep reviewed broad pairs even if a later exact candidate exists.
        reviewed_broad = {d for (t, d, fp), row in old.items()
                          if t == key and d in steam and any(row[f] for f in EDITABLE)
                          and fp == fingerprint(target, source[d], steam[d]['steam_appid'])}
        proposed |= reviewed_broad
        base = dict.fromkeys(BASE + EXTRA, '')
        base.update(target_id=key, target_title=target['title'],
                    target_collection=target['collection'], target_platforms=target['platforms'],
                    target_boosteroid_url=target.get('url', ''),
                    target_store_urls=target['store_urls'], target_developer=target['developer'],
                    target_publisher=target['publisher'])
        candidates = []
        for donor_id in proposed:
            donor, cached = source[donor_id], steam[donor_id]
            appid = cached['steam_appid']
            fp = fingerprint(target, donor, appid)
            prior = old.get((key, donor_id, fp))
            is_broad = broad or (donor_id not in exact and donor_id not in retained)
            agreed, flags = [], []
            conflicts = numeric_conflicts(target['title'], donor['title'])
            flags.extend(conflicts)
            for field in ('developer', 'publisher'):
                a, b = companies(target[field]), companies(donor[field])
                if a and b:
                    if a == b:
                        agreed.append(field)
                    else:
                        flags.append('conflicting_' + field)
            if not agreed:
                flags.append('no_company_corroboration')
            if VARIANT.search(title) or VARIANT.search(normalized(donor['title'])):
                flags.append('variant_requires_separate_review')
            if (cached['api_status'] != 'ok' or cached['content_type'] != 'game'
                    or not appid or steam_appids(donor) != {appid}):
                flags.append('unverified_cached_game')
            similarity = round(100 * SequenceMatcher(None, title, normalized(donor['title']), autojunk=False).ratio())
            strategy = (prior.get('match_strategy', 'existing') if prior and not is_broad
                        else 'first_word' if is_broad else 'normalized_exact')
            status = ('broad_candidate' if is_broad else 'multiple_donors' if len(proposed) > 1
                      else 'reviewable' if not flags else 'insufficient_evidence')
            confidence = ('low' if is_broad or flags or len(proposed) > 1
                          else 'high' if len(agreed) == 2 else 'medium')
            if conflicts:
                status, confidence = NUMERIC_CONFLICT, 'none'
            row = dict(base, donor_id=donor_id, donor_title=donor['title'],
                       donor_collection=donor['collection'], donor_boosteroid_url=donor.get('url', ''),
                       donor_steam_appid=appid,
                       donor_steam_url=f'https://store.steampowered.com/app/{appid}/' if appid.isascii() and appid.isdecimal() else '',
                       donor_developer=donor['developer'], donor_publisher=donor['publisher'],
                       steam_cached_developer=cached['developer'], steam_cached_publisher=cached['publisher'],
                       steam_content_type=cached['content_type'], steam_api_status=cached['api_status'],
                       audit_status=status, automatic_confidence=confidence,
                       corroborating_fields='|'.join(agreed), audit_reasons='|'.join(flags),
                       available_fields='|'.join(f for f in ('short_description', 'long_description') if cached[f]),
                       fingerprint=fp, match_strategy=strategy, title_similarity=str(similarity))
            if prior:
                for field in EDITABLE:
                    row[field] = prior[field]
                transferred.add(pair_key(prior))
            candidates.append(row)
        candidates.sort(key=lambda row: (-int(row['title_similarity']),
                                         -len(row['corroborating_fields'].split('|')) if row['corroborating_fields'] else 0,
                                         bool(row['audit_reasons']), int(row['donor_id'])))
        members = groups.get(title, [key])
        if not candidates:
            row = dict(base, audit_status='unmatched', automatic_confidence='none', match_strategy='unmatched')
            prior = old.get(pair_key(row))
            if prior:
                for field in EDITABLE:
                    row[field] = prior[field]
                transferred.add(pair_key(prior))
            candidates = [row]
        for rank, row in enumerate(candidates, 1):
            row.update(candidate_rank=str(rank) if row['donor_id'] else '',
                       candidate_count=str(len(proposed)), group_ids='|'.join(members),
                       group_size=str(len(members)))
            output.append(row)
    if any(pair_key(r) not in transferred and any(r[f] for f in EDITABLE) for r in previous):
        raise ValueError('Previous reviewed pairs no longer match; reconcile explicitly')
    order = {'normalized_exact': 0, 'first_word': 1, 'existing': 2, 'unmatched': 3}
    best = defaultdict(int)
    for row in output:
        best[row['target_id']] = max(best[row['target_id']], int(row['title_similarity'] or '0'))
    output.sort(key=lambda r: (order[r['match_strategy']],
                              -best[r['target_id']] if r['match_strategy'] == 'first_word' else 0,
                              r['target_title'].casefold(), int(r['target_id']), int(r['candidate_rank'] or '0')))
    return {k: v for k, v in sorted(groups.items()) if len(v) > 1}, output


def confirmed_groups(rows):
    """Group explicit positive edges; expose contradictory or multi-App-ID groups."""
    graph, appids = defaultdict(set), defaultdict(set)
    for row in rows:
        if row['donor_id'] and effective_decision(row) == 'same_game':
            a, b = row['target_id'], row['donor_id']
            graph[a].add(b)
            graph[b].add(a)
            if row['donor_steam_appid']:
                appids[b].add(row['donor_steam_appid'])
    rejected = [(r['target_id'], r['donor_id']) for r in rows if effective_decision(r) == 'different_game']
    seen, groups = set(), []
    for key in sorted(graph, key=int):
        if key in seen:
            continue
        pending, members = [key], set()
        while pending:
            current = pending.pop()
            if current not in members:
                members.add(current)
                pending.extend(graph[current] - members)
        seen.update(members)
        ids = sorted({appid for member in members for appid in appids[member]})
        groups.append({'ids': sorted(members, key=int), 'steam_appids': ids,
                       'multiple_steam_appids': len(ids) > 1,
                       'conflicting_rejections': sorted([list(p) for p in rejected if set(p) <= members])})
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--curated-dir', required=True, type=Path)
    parser.add_argument('--previous-review', type=Path)
    parser.add_argument('--report-dir', required=True, type=Path)
    args = parser.parse_args()
    try:
        source = source_rows(args.source)
        full = read_curated(args.curated_dir / FULL_NAME)
        steam = read_curated(args.curated_dir / STEAM_NAME)
        groups, rows = discover(source, full, steam, read_review(args.previous_review))
        args.report_dir.mkdir(parents=True, exist_ok=False)
        with (args.report_dir / 'expanded-review.csv').open('x', encoding='utf-8-sig', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=BASE + EXTRA, delimiter=';')
            writer.writeheader()
            writer.writerows(rows)
        report = {'candidate_groups': groups, 'confirmed_groups': confirmed_groups(rows)}
        (args.report_dir / 'groups.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'targets': len({r['target_id'] for r in rows}), 'rows': len(rows),
                          'strategies': dict(Counter(r['match_strategy'] for r in rows)),
                          'group_sizes': dict(Counter(map(len, groups.values()))),
                          'preserved_decisions': sum(bool(r['manual_decision']) for r in rows),
                          'automatic_unmatches': sum(r['audit_status'] == NUMERIC_CONFLICT for r in rows),
                          'manual_positive_conflicts': sum(r['audit_status'] == NUMERIC_CONFLICT and
                                                           r['manual_decision'] == 'same_game' for r in rows)}, indent=2))
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.exit(1, f'Error: {exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
