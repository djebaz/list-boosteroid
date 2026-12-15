"""Offline enrichment of a Boosteroid CSV from saved Steam appdetails JSON."""
import argparse
import csv
import json
import re
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html import escape
from html.parser import HTMLParser
from pathlib import Path

from catalogue_model import missing, safe_cover
from game_identity import assign_groups, identity_decision
from steam_identity import load_registry, resolve_source
from steam_playtests import PLAYTEST_SUFFIX, playtest_name, read_playtest_ids
from steam_price_history import load_state

FIELDS = [
    'boosteroid_id', 'boosteroid_collection', 'title', 'steam_appid', 'store_url',
    'developer', 'publisher', 'short_description', 'long_description',
    'boosteroid_genres', 'boosteroid_genre_ids', 'steam_genres', 'steam_genre_ids',
    'steam_categories', 'steam_category_ids', 'steam_tags', 'steam_tag_weights', 'content_type',
    'single_player', 'multiplayer', 'coop', 'pvp', 'local_multiplayer',
    'online_multiplayer', 'split_screen', 'controller_support',
    'age_rating', 'content_warnings',
    'is_free', 'availability', 'price_original', 'price_current', 'currency', 'discount_percent',
    'release_date', 'coming_soon', 'metacritic_score', 'recommendations_count',
    'dlc_count', 'cover_image', 'api_status', 'collected_at',
]
LEGACY_FIELDS = FIELDS.copy()
PREVIOUS_FIELDS = LEGACY_FIELDS + ['game_group_id']
FIELDS = PREVIOUS_FIELDS + ['launch_platforms']
assert len(FIELDS) == 44
TRIAL_SUFFIX = re.compile(r'\b(?:(free)\s+)?trial\s*[)\]]*\s*$', re.I)


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.hidden += 1
        if tag in ('br', 'p', 'li', 'div'):
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self.hidden:
            self.hidden -= 1
        if tag in ('p', 'li', 'div'):
            self.parts.append(' ')

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def text(value):
    if not value:
        return ''
    parser = PlainText()
    parser.feed(str(value))
    parser.close()
    return ' '.join(''.join(parser.parts).split())


DESCRIPTION_FORMAT = '@boosteroid-description-v1\n'


class DescriptionText(HTMLParser):
    """Convert source markup to normalized text runs with catalogue-owned styles."""

    HEADINGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
    BLOCKS = HEADINGS | {'p', 'div', 'section', 'article', 'blockquote', 'ul', 'ol', 'hr'}
    EMPHASIS = {'b', 'strong', 'i', 'em'}
    HIDDEN = {'script', 'style'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.pending = 0
        self.space = False
        self.hidden = 0
        self.styles = []
        self.lists = []
        self.items = []

    def boundary(self, count, *, additive=False):
        self.pending = min(2, self.pending + count) if additive else max(self.pending, count)
        self.space = False

    def append(self, value, style=''):
        if self.parts and self.parts[-1][0] == style:
            self.parts[-1] = (style, self.parts[-1][1] + value)
        else:
            self.parts.append((style, value))

    def style(self):
        heading = next((tag for tag in reversed(self.styles) if tag in self.HEADINGS), '')
        if heading:
            return 'major' if heading in ('h1', 'h2') else 'minor'
        bold = any(tag in ('b', 'strong') for tag in self.styles)
        italic = any(tag in ('i', 'em') for tag in self.styles)
        return 'bold-italic' if bold and italic else 'bold' if bold else 'italic' if italic else ''

    def handle_starttag(self, tag, attrs):
        if tag in self.HIDDEN:
            self.hidden += 1
        if self.hidden:
            return
        if tag in self.HEADINGS or tag in self.EMPHASIS:
            self.styles.append(tag)
        if tag in ('ul', 'ol'):
            self.lists.append(0 if tag == 'ol' else None)
        if tag == 'li':
            self.boundary(1)
            # Delay markers until actual text, including <li><p>...</p>.
            self.items.append(True)
        elif not (self.items and self.items[-1]):
            if tag == 'br':
                self.boundary(1, additive=True)
            elif tag in self.BLOCKS:
                self.boundary(2)

    def handle_endtag(self, tag):
        if tag in self.HIDDEN and self.hidden:
            self.hidden -= 1
            return
        if self.hidden:
            return
        if tag in self.styles:
            index = len(self.styles) - 1 - self.styles[::-1].index(tag)
            del self.styles[index:]
        if tag == 'li' and self.items:
            if not self.items.pop():
                # A nested paragraph must not insert a blank line between items.
                self.pending = 1
                self.space = False
        elif tag in self.BLOCKS and not (self.items and self.items[-1]):
            self.boundary(2)
        if tag in ('ul', 'ol') and self.lists:
            self.lists.pop()

    def handle_data(self, data):
        if self.hidden:
            return
        value = ' '.join(data.split())
        if not value:
            if not self.pending and not (self.items and self.items[-1]):
                self.space = self.space or bool(data)
            return
        if self.pending:
            if self.parts:
                self.append('\n' * self.pending)
            self.pending = 0
            self.space = False
        elif self.parts and (self.space or data[0].isspace()):
            self.append(' ', self.style())
        if self.items and self.items[-1]:
            marker = '• '
            if self.lists and self.lists[-1] is not None:
                self.lists[-1] += 1
                marker = f'{self.lists[-1]}. '
            self.append(marker)
            self.items[-1] = False
        self.append(value, self.style())
        self.space = data[-1].isspace()

    def formatted(self):
        plain = ''.join(value for _, value in self.parts)
        if not any(style for style, _ in self.parts) and not plain.startswith(DESCRIPTION_FORMAT):
            return plain
        # The format is a versioned string of text and fixed style runs, not source HTML.
        return DESCRIPTION_FORMAT + ''.join(
            f'<{style}>{escape(value, quote=False)}</{style}>' if style else escape(value, quote=False)
            for style, value in self.parts
        )


def description_text(value):
    """Return readable text with optional versioned heading and emphasis runs."""
    if not value:
        return ''
    parser = DescriptionText()
    parser.feed(str(value))
    parser.close()
    return parser.formatted()


def joined(values):
    if not isinstance(values, list):
        return ''
    return '|'.join(dict.fromkeys(str(v).strip() for v in values if v is not None and str(v).strip()))


def boolean(value):
    if value is True or str(value).strip().lower() == 'true':
        return 'true'
    if value is False or str(value).strip().lower() == 'false':
        return 'false'
    return ''


def money(value):
    if value is None or isinstance(value, bool):
        return ''
    try:
        amount = Decimal(str(value)) / Decimal(100)
        return format(amount, '.2f') if amount.is_finite() else ''
    except (InvalidOperation, ValueError):
        return ''


def resolve_json_folder(folder):
    if not folder.is_dir():
        raise ValueError(f'JSON folder does not exist: {folder}')
    # Accept either the raw folder or its parent export folder.
    return folder / 'raw' if (folder / 'raw').is_dir() else folder


def load_response(folder, appid, cache):
    if appid in cache:
        return cache[appid]
    path = folder / f'{appid}.json'
    data, stamp = {}, ''
    if not path.is_file():
        status = 'missing_json'
    else:
        try:
            payload = json.loads(path.read_text(encoding='utf-8-sig'))
            entry = payload.get(appid) if isinstance(payload, dict) else None
            if not isinstance(entry, dict) or not isinstance(entry.get('success'), bool):
                raise ValueError('Expected {appid: {success: boolean, data: ...}}')
            stamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
            if entry['success'] is False:
                status = 'api_success_false'
            else:
                if not isinstance(entry.get('data'), dict):
                    raise ValueError('Successful response has no data object')
                data = entry['data']
                if str(data.get('steam_appid')) != appid:
                    status, data = 'appid_redirect', {}
                else:
                    status = 'ok'
        except (OSError, ValueError, TypeError):
            status, data = 'invalid_json', {}
    cache[appid] = (status, data, stamp)
    return cache[appid]


def has_steam(value):
    return 'steam' in (value or '').lower()


def availability(data, status, audit=None):
    """Acquisition evidence, not Boosteroid playability or a global guarantee."""
    if status != 'ok':
        return 'unknown_' + status
    if audit:
        codes = {
            'delisted': 'delisted',
            'unlisted_no_base_purchase': 'unlisted',
            'withdrawn_no_base_purchase': 'delisted',
            'coming_soon': 'coming_soon',
            'invite_only': 'invite_only',
            'hub_with_purchases': 'true',
            'subscription_only_wrong_edition': 'ea_play',
            'free_friend_pass': 'true',
            'included_with_purchase': 'true',
            'bundle_purchase': 'true',
        }
        return codes[audit['availability']]
    if (data.get('release_date') or {}).get('coming_soon') is True:
        return 'coming_soon'
    if data.get('is_free') is True:
        return 'true'
    price = data.get('price_overview')
    if isinstance(price, dict) and money(price.get('final')) != '':
        return 'true'
    subs = [sub for group in data.get('package_groups', []) if isinstance(group, dict)
            for sub in group.get('subs', []) if isinstance(sub, dict)]
    if subs:
        # Packages can represent commercial licenses, subscriptions or other games.
        # Never treat a zero-priced subscription entitlement as a free full game.
        return 'check_package'
    if data.get('fullgame') or data.get('type') == 'dlc':
        return 'requires_base'
    return 'no_offer'


def load_availability_audit(path):
    if path is None:
        return {}
    valid = {'delisted', 'unlisted_no_base_purchase', 'withdrawn_no_base_purchase',
             'coming_soon', 'invite_only', 'hub_with_purchases',
             'subscription_only_wrong_edition', 'free_friend_pass',
             'included_with_purchase', 'bundle_purchase'}
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle, delimiter=';')
        if not {'appid', 'availability', 'checked_at'} <= set(reader.fieldnames or []):
            raise ValueError('Invalid availability audit CSV header')
        result = {}
        for row in reader:
            if row['availability'] not in valid or not row['appid'].isdigit():
                raise ValueError('Invalid availability audit entry')
            if row['appid'] in result:
                raise ValueError('Duplicate availability audit App ID')
            result[row['appid']] = row
        return result

def load_user_tags(path):
    """Read aligned English tag/weight pairs by App ID; never infer missing tags."""
    if path is None:
        return {}
    result = {}
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle, delimiter=';')
        fields = set(reader.fieldnames or [])
        weights_column = 'steam_tag_weights' if 'steam_tag_weights' in fields else 'steam_tags_votes'
        if not {'steam_appid', 'steam_tags', weights_column} <= fields:
            raise ValueError('Tags CSV requires steam_appid, steam_tags and steam_tag_weights (or steam_tags_votes).')
        for line, row in enumerate(reader, 2):
            appid = (row.get('steam_appid') or '').strip()
            names_text = row.get('steam_tags') or ''
            weights_text = row.get(weights_column) or ''
            if not names_text.strip() and not weights_text.strip():
                continue
            if not appid.isdigit() or int(appid) <= 0:
                raise ValueError(f'Invalid tags App ID at line {line}')
            names = [value.strip() for value in names_text.split('|')]
            weights = [value.strip() for value in weights_text.split('|')]
            if len(names) != len(weights) or any(not name for name in names):
                raise ValueError(f'Misaligned or empty tags at line {line}')
            if any(not weight.isascii() or not weight.isdigit() for weight in weights):
                raise ValueError(f'Invalid tag weight at line {line}')
            # Sort pairs, never columns separately; retain every supplied tag.
            pairs = sorted(zip(names, map(int, weights)), key=lambda pair: -pair[1])
            value = ('|'.join(name for name, _ in pairs), '|'.join(str(weight) for _, weight in pairs))
            if appid in result and result[appid] != value:
                raise ValueError(f'Conflicting tag records for App ID {appid}')
            result[appid] = value
    return result


def steam_variant(title, source_free):
    if PLAYTEST_SUFFIX.search(title):
        return 'beta'
    trial = TRIAL_SUFFIX.search(title)
    if re.search(r'\bdemo\b', title, re.I) or (trial and (trial.group(1) or source_free == 'true')):
        return 'demo'
    return ''


def can_use_steam_tags(record):
    status = record['api_status']
    if status in {'not_steam', 'missing_appid', 'variant_appid', 'appid_redirect'}:
        return False
    return status == 'ok' or record['content_type'] not in {'beta', 'demo'}


def apply_user_tags(record, tags):
    if can_use_steam_tags(record):
        record['steam_tags'], record['steam_tag_weights'] = tags.get(record['steam_appid'], ('', ''))


PLAYTEST_CONTEXT_FIELDS = (
    ('developer', 'Developer'), ('publisher', 'Publisher'),
    ('boosteroid_genres', 'Boosteroid genres'), ('steam_genres', 'Steam genres'),
    ('steam_categories', 'Steam categories'), ('steam_tags', 'Steam tags'),
    ('single_player', 'Single-player'), ('multiplayer', 'Multiplayer'),
    ('coop', 'Co-op'), ('pvp', 'PvP'), ('local_multiplayer', 'Local multiplayer'),
    ('online_multiplayer', 'Online multiplayer'), ('split_screen', 'Split screen'),
    ('controller_support', 'Controller support'), ('age_rating', 'Age rating'),
    ('content_warnings', 'Content warnings'), ('is_free', 'Free game'),
    ('availability', 'Offer availability'), ('price_current', 'Current price'),
    ('price_original', 'Original price'), ('currency', 'Currency'),
    ('discount_percent', 'Discount (%)'), ('release_date', 'Release date'),
    ('coming_soon', 'Coming soon'), ('metacritic_score', 'Steam-sourced Metacritic'),
    ('recommendations_count', 'Steam recommendations'), ('dlc_count', 'DLC count'),
)


def playtest_parent_id(playtest):
    appid = str(playtest.get('parent_appid') or playtest.get('source_appid', ''))
    return appid if appid.isascii() and appid.isdecimal() and appid != playtest.get('appid') else ''


def fill_playtest_display_fallback(record, playtest, parents, folder, cache, audit, tags):
    """Show missing fields from the verified base game without changing facet inputs."""
    if record['content_type'] != 'beta' or record['steam_appid'] != playtest.get('appid'):
        return
    parent_appid = playtest_parent_id(playtest)
    if not parent_appid:
        return
    parent = parents.get(parent_appid)
    if parent is None:
        parent = enrich({'platforms': 'steam',
                         'store_urls': f'https://store.steampowered.com/app/{parent_appid}/'},
                        folder, cache, audit)
        if parent['api_status'] != 'ok' or parent['content_type'] != 'game':
            return
        apply_user_tags(parent, tags)
        parents[parent_appid] = parent

    cover = parent['cover_image']
    if missing(record['cover_image']) and safe_cover(cover, parent_appid):
        record['cover_image'] = cover
    if missing(record['short_description']) and not missing(parent['short_description']):
        record['short_description'] = 'Base game · ' + parent['short_description']

    description = record['long_description']
    if missing(description):
        description = ''
        if not missing(parent['long_description']):
            description = parent['long_description']
            if description.startswith(DESCRIPTION_FORMAT):
                description = DESCRIPTION_FORMAT + '<major>Base game description</major>\n\n' + (
                    description[len(DESCRIPTION_FORMAT):])
            else:
                description = 'Base game description\n\n' + description

    context = []
    for field, label in PLAYTEST_CONTEXT_FIELDS:
        current = '' if record[field] is None else str(record[field])
        fallback = '' if parent[field] is None else str(parent[field])
        if not (missing(current) or current.startswith('unknown_')):
            continue
        if missing(fallback) or fallback.startswith('unknown_'):
            continue
        if field == 'availability':
            fallback = 'Offer available' if fallback == 'true' else fallback.replace('_', ' ')
        elif fallback in ('true', 'false'):
            fallback = 'Yes' if fallback == 'true' else 'No'
        else:
            fallback = fallback.replace('|', ' · ')
        context.append(f'{escape(label)} · {escape(fallback)}')

    if context:
        if description.startswith(DESCRIPTION_FORMAT):
            description = description[len(DESCRIPTION_FORMAT):]
        else:
            description = escape(description)
        context_section = '<major>Base game metadata</major>\n' + '\n'.join(context)
        description = DESCRIPTION_FORMAT + (
            description + '\n\n' + context_section if description else context_section)
    record['long_description'] = description


def enrich(row, folder, cache, audit=None, playtest_ids=None, steam_prices=None, registry=None):
    result = dict.fromkeys(FIELDS, '')
    result.update({
        'boosteroid_id': row.get('id', ''),
        'boosteroid_collection': row.get('collection', ''),
        'title': row.get('title', ''),
        'store_url': row.get('store_urls', ''),
        'launch_platforms': row.get('launch_platforms', ''),
        'developer': row.get('developer', ''),
        'publisher': row.get('publisher', ''),
        'boosteroid_genres': row.get('genres', ''),
        'boosteroid_genre_ids': row.get('genre_ids', ''),
        'is_free': boolean(row.get('is_free', '')),
        'availability': 'unknown_not_steam',
    })
    steam, appid, provenance = resolve_source(row, registry or {})
    if not steam:
        result['api_status'] = 'not_steam'
        return result
    variant = steam_variant(result['title'], result['is_free'])
    result['content_type'] = variant
    if not appid:
        result['api_status'] = 'missing_appid'
        result['availability'] = 'unknown_missing_appid'
        return result
    playtest = (playtest_ids or {}).get(result['boosteroid_id'], {})
    verified_playtest = (variant == 'beta' and playtest.get('source_appid') == appid
                         and str(playtest.get('appid', '')).isdigit())
    if verified_playtest:
        appid = str(playtest['appid'])
    result['steam_appid'] = appid
    if provenance != 'recovered_registry':
        result['store_url'] = f'https://store.steampowered.com/app/{appid}/'
    status, data, stamp = load_response(folder, appid, cache)
    kind = data.get('type', '')
    # Appdetails can report a declared playtest as a game with is_free=false.
    steam_title = text(data.get('name'))
    if (status == 'ok' and provenance == 'recovered_registry'
            and (kind != 'game' or identity_decision(registry[row['id']]['steam_title'], steam_title)[0] != 'same_game')):
        status = 'variant_appid'
    if verified_playtest and playtest_name(steam_title) != playtest_name(result['title']):
        verified_playtest = False
        if status == 'ok':
            status = 'variant_appid'
    if verified_playtest or (variant == 'beta' and (kind == 'playtest' or (
            kind == 'demo' and PLAYTEST_SUFFIX.search(steam_title)))):
        kind = 'beta'
    if status == 'ok' and variant and kind != variant:
        # A parent app can be the right landing page for a different product.
        status = 'variant_appid'
    result.update(api_status=status, collected_at=stamp)
    audited_offer = (audit or {}).get(appid)
    result['availability'] = availability(data, status, audited_offer)
    if status != 'ok':
        return result
    if verified_playtest and not audited_offer:
        result['availability'] = 'unknown_playtest'
    result.update({
        'developer': joined(data.get('developers')) or result['developer'],
        'publisher': joined(data.get('publishers')) or result['publisher'],
        'short_description': text(data.get('short_description')),
        'long_description': description_text(data.get('about_the_game')) or description_text(data.get('detailed_description')),
        'content_type': 'beta' if verified_playtest else data.get('type', ''),
        'is_free': result['is_free'] if verified_playtest else boolean(data.get('is_free')),
        'cover_image': data.get('header_image', ''),
    })
    for key, label_column, id_column in [
        ('genres', 'steam_genres', 'steam_genre_ids'),
        ('categories', 'steam_categories', 'steam_category_ids'),
    ]:
        items = data.get(key)
        if isinstance(items, list):
            # Keep label/ID positions aligned: different IDs may share a label.
            pairs = list(dict.fromkeys(
                (str(i.get('id', '')).strip(), text(i.get('description')))
                for i in items if isinstance(i, dict)))
            result[label_column] = '|'.join(label for _, label in pairs)
            result[id_column] = '|'.join(identifier for identifier, _ in pairs)
    categories = data.get('categories')
    if isinstance(categories, list):
        ids = {str(c.get('id')) for c in categories if isinstance(c, dict)}
        flags = {
            'single_player': {'2'},
            'multiplayer': {'1', '9', '20', '24', '36', '37', '38', '39', '47', '48', '49'},
            'coop': {'9', '38', '39', '48'},
            'pvp': {'36', '37', '47', '49'},
            'local_multiplayer': {'24', '37', '39'},
            'online_multiplayer': {'36', '38', '20'},
            'split_screen': {'24', '37', '39'},
        }
        for column, category_ids in flags.items():
            result[column] = boolean(bool(ids & category_ids))
        if '28' in ids:
            result['controller_support'] = 'full'
        elif '18' in ids:
            result['controller_support'] = 'partial'
    if data.get('controller_support'):
        result['controller_support'] = data['controller_support']
    # No controller category is not proof of incompatibility: leave unknown blank.
    ratings = data.get('ratings') or {}
    pegi = ratings.get('pegi') or {} if isinstance(ratings, dict) else {}
    if isinstance(pegi, dict) and pegi.get('rating'):
        result['age_rating'] = f"PEGI {pegi['rating']}"
    elif str(data.get('required_age', '')).isdigit() and int(data['required_age']) > 0:
        result['age_rating'] = f"Required age {data['required_age']}+"
    descriptors = data.get('content_descriptors') or {}
    warnings = [text(pegi.get('descriptors'))] if isinstance(pegi, dict) else []
    if isinstance(descriptors, dict):
        warnings.append(text(descriptors.get('notes')))
        if descriptors.get('ids'):
            warnings.append('Steam content descriptor IDs: ' + joined(descriptors['ids']))
    result['content_warnings'] = joined([w for w in warnings if w])
    price = data.get('price_overview')
    if isinstance(price, dict) and not verified_playtest:
        result.update(price_original=money(price.get('initial')), price_current=money(price.get('final')),
                      currency=price.get('currency', ''), discount_percent=price.get('discount_percent', ''))
    points = (steam_prices or {}).get(appid)
    if points and not verified_playtest and kind not in ('beta', 'demo', 'playtest'):
        _, initial, final, discount, permanent_free = points[-1]
        result.update(price_original=money(initial), price_current=money(final), currency='EUR',
                      discount_percent=discount, is_free=boolean(permanent_free))
    release = data.get('release_date')
    if isinstance(release, dict):
        result.update(release_date=release.get('date', ''), coming_soon=boolean(release.get('coming_soon')))
    metacritic = data.get('metacritic') or {}
    recommendations = data.get('recommendations') or {}
    if isinstance(metacritic, dict):
        result['metacritic_score'] = metacritic.get('score', '')
    if isinstance(recommendations, dict):
        result['recommendations_count'] = recommendations.get('total', '')
    if isinstance(data.get('dlc'), list):
        result['dlc_count'] = len(data['dlc'])
    return result


def stable_catalogue_rows(records, previous_path):
    """Preserve timestamps for unchanged rows and order by collection and ID."""
    previous = {}
    comparison_fields = FIELDS
    if previous_path.exists():
        with previous_path.open(encoding='utf-8-sig', newline='') as handle:
            reader = csv.DictReader(handle, delimiter=';', strict=True)
            if reader.fieldnames not in (FIELDS, PREVIOUS_FIELDS, LEGACY_FIELDS):
                raise ValueError(f'Unexpected previous CSV columns: {previous_path}')
            if reader.fieldnames == LEGACY_FIELDS:
                comparison_fields = LEGACY_FIELDS + ['launch_platforms']
            elif reader.fieldnames == PREVIOUS_FIELDS:
                comparison_fields = FIELDS
            for row in reader:
                identifier = row['boosteroid_id']
                if not identifier or identifier in previous or None in row or None in row.values():
                    raise ValueError(f'Malformed or duplicate previous row: {previous_path}')
                previous[identifier] = row

    seen = set()
    for record in records:
        identifier = str(record['boosteroid_id'])
        if not identifier or identifier in seen:
            raise ValueError(f'Missing or duplicate Boosteroid ID: {identifier}')
        seen.add(identifier)
        old = previous.get(identifier)
        if old is not None and all(
            old.get(field, '') == ('' if record[field] is None else str(record[field]))
            for field in comparison_fields if field != 'collected_at'
        ):
            record['collected_at'] = old['collected_at']

    def sort_key(record):
        identifier = str(record['boosteroid_id'])
        # Match the exporter convention: collection first, descending numeric ID.
        return (record['boosteroid_collection'], not identifier.isdecimal(),
                -int(identifier) if identifier.isdecimal() else 0, identifier)

    records.sort(key=sort_key)


def main():
    parser = argparse.ArgumentParser(description='Build the curated 44-column CSV from cached appdetails. Exports all source rows plus boosteroid-only_steam_curated.csv; enriches Steam rows only. Optional batched tag fetching with -f.')
    parser.add_argument('-i', '--input', type=Path, default=Path(__file__).resolve().parents[1] / 'data/input/boosteroid-catalogue.csv', help='Original Boosteroid CSV, semicolon-delimited UTF-8.')
    parser.add_argument('-j', '--json-folder', type=Path, default=Path(__file__).resolve().parents[1] / 'data/cache/steam-appdetails/raw', help='Folder of <appid>.json files, or parent containing raw/.')
    parser.add_argument('-o', '--output', type=Path, default=Path(__file__).resolve().parents[1] / 'data/output/boosteroid-curated.csv', help='Destination CSV (UTF-8 BOM, semicolon-delimited).')
    tag_source = parser.add_mutually_exclusive_group()
    tag_source.add_argument('-f', '--fetch-tags', action='store_true', help='Fetch English community tags in batches, with a resumable cache (network).')
    tag_source.add_argument('--cached-tags-only', action='store_true', help='Use saved Steam tags without contacting Steam.')
    parser.add_argument('--tags-cache', type=Path, help='Tags cache folder (default: data/cache/steam-tags).')
    parser.add_argument('--tags-batch', type=int, default=100, help='App IDs per tags request, 1..100 (default: 100).')
    tag_source.add_argument('-t', '--tags-csv', type=Path, help='Optional English Steam user-tags CSV; retains all supplied tag/weight pairs, joined by App ID.')
    parser.add_argument('-a', '--availability-audit', type=Path, help='Optional local Steam page audit CSV; overrides API heuristics for audited IDs.')
    parser.add_argument('--steam-price-state', type=Path, help='Apply verified French Steam prices without changing the appdetails cache.')
    parser.add_argument('--steam-only', action='store_true', help='Keep only Steam rows instead of all source rows.')
    parser.add_argument('--dry-run', action='store_true', help='Validate and summarize without writing output.')
    parser.add_argument('-S', '--stable-timestamps', action='store_true', help='Preserve collected_at for unchanged rows from the existing output CSV and use stable row ordering.')
    parser.add_argument('--force', action='store_true', help='Allow replacing an existing output CSV.')
    args = parser.parse_args()
    try:
        if not 1 <= args.tags_batch <= 100:
            raise ValueError('--tags-batch must be between 1 and 100.')
        folder = resolve_json_folder(args.json_folder)
        steam_output = args.output.parent / 'boosteroid-only_steam_curated.csv'
        output_paths = [args.output] if args.steam_only else [args.output, steam_output]
        if len({p.resolve() for p in output_paths}) != len(output_paths):
            raise ValueError('Use a different -o filename for the full export, or add --steam-only.')
        input_paths = [args.input, args.tags_csv, args.availability_audit, args.steam_price_state]
        if any(source.resolve() == destination.resolve() for source in input_paths if source is not None for destination in output_paths):
            raise ValueError('Outputs must differ from all input CSVs.')
        if args.output.suffix.lower() != '.csv':
            raise ValueError('Output filename must end with .csv.')
        if any(p.exists() for p in output_paths) and not args.force and not args.dry_run:
            raise ValueError('Output already exists; use --force to replace it.')
        with args.input.open(encoding='utf-8-sig', newline='') as handle:
            reader = csv.DictReader(handle, delimiter=';')
            required = {'id', 'title', 'platforms', 'store_urls'}
            if not required <= set(reader.fieldnames or []):
                raise ValueError('Missing required source columns: ' + ', '.join(sorted(required - set(reader.fieldnames or []))))
            rows = list(reader)
        cache = {}
        audit = load_availability_audit(args.availability_audit)
        tags = load_user_tags(args.tags_csv)
        playtest_ids = read_playtest_ids(folder, args.input)
        steam_prices = load_state(args.steam_price_state)['apps']
        registry = load_registry()
        enriched = [enrich(row, folder, cache, audit, playtest_ids, steam_prices, registry) for row in rows]
        assign_groups(enriched)
        if args.steam_only:
            pairs = [(row, record) for row, record in zip(rows, enriched) if record['api_status'] != 'not_steam']
            rows = [row for row, _ in pairs]
            enriched = [record for _, record in pairs]
        if (args.fetch_tags or args.cached_tags_only) and not args.dry_run:
            from fetch_steam_tags import collect_user_tags
            ids = [r['steam_appid'] for r in enriched if r['steam_appid'] and can_use_steam_tags(r)]
            ids.extend(parent_appid for playtest in playtest_ids.values()
                       if (parent_appid := playtest_parent_id(playtest)))
            tags = collect_user_tags(ids, args.tags_cache or Path(__file__).resolve().parents[1] / 'data/cache/steam-tags',
                                     args.tags_batch, cached_only=args.cached_tags_only)
        # Normalize source lists too, but never prose such as descriptions/warnings.
        for record in enriched:
            apply_user_tags(record, tags)
            for column in ('developer', 'publisher', 'store_url', 'boosteroid_genres', 'boosteroid_genre_ids'):
                record[column] = '|'.join(part.strip() for part in record[column].split('|'))
        parents = {record['steam_appid']: record for record in enriched
                   if record['steam_appid'] and record['content_type'] == 'game'
                   and record['api_status'] == 'ok'}
        for record in enriched:
            playtest = playtest_ids.get(record['boosteroid_id'])
            if playtest:
                fill_playtest_display_fallback(record, playtest, parents, folder, cache, audit, tags)
        steam_enriched = [record for record in enriched if record['api_status'] != 'not_steam']
        if args.stable_timestamps:
            stable_catalogue_rows(enriched, args.output)
            # The full export is authoritative; share its timestamps and order with the Steam subset.
            steam_ids = {record['boosteroid_id'] for record in steam_enriched}
            steam_enriched = [record for record in enriched if record['boosteroid_id'] in steam_ids]
        exports = [(args.output, enriched)]
        if not args.steam_only:
            exports.append((steam_output, steam_enriched))
        summary = {'rows': len(enriched), 'columns': len(FIELDS), 'rows_with_tags': sum(bool(r['steam_tags']) for r in enriched), 'tags_source': 'steam_api' if args.fetch_tags else (str(args.tags_csv) if args.tags_csv else None), 'statuses': dict(Counter(r['api_status'] for r in enriched)), 'unique_steam_appids': len(cache), 'output': str(args.output), 'dry_run': args.dry_run, 'exports': [{'path': str(path), 'rows': len(records), 'columns': len(FIELDS)} for path, records in exports]}
        if not args.dry_run:
            for path, records in exports:
                path.parent.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix('.csv.tmp')
                with temporary.open('w', encoding='utf-8-sig', newline='') as handle:
                    # Canonical LF bytes, including newlines inside quoted fields,
                    # so Git checkout and the validated artifact remain identical.
                    writer = csv.DictWriter(handle, fieldnames=FIELDS, delimiter=';', lineterminator='\n')
                    writer.writeheader()
                    writer.writerows({
                        key: value.replace('\r\n', '\n').replace('\r', '\n')
                        if isinstance(value, str) else value
                        for key, value in record.items()
                    } for record in records)
                temporary.replace(path)
        print(json.dumps(summary, ensure_ascii=True, indent=2))
    except (OSError, ValueError, csv.Error) as exc:
        parser.exit(1, f'Error: {exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())










