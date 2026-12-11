"""Generic, offline same-title and same-edition catalogue identity rules."""
import hashlib
import re
import unicodedata
from collections import defaultdict

SUFFIX = re.compile(r'\s*[([](?:xbox|steam|epic(?: games(?: store)?)?|gog|ea(?: app)?|origin|ubisoft(?: connect)?|uplay|battle\.?net|rockstar(?: games)?|microsoft store|windows store|fanatical|wargaming(?:net)?)[)\]]\s*$', re.I)
ARTICLES = {'the', 'a', 'an'}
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



# Keep explicit edition labels in the identity. Never strip these as storefronts.
EDITION = re.compile(
    r'\b(?:goty|game of the year|raw|row|remaster(?:ed)?|remake|enhanced|legacy|'
    r'deluxe|definitive|ultimate|(?:complete|standard|gold|global|premium|'
    r'collector s|anniversary|special|regional) edition)\b', re.I)


def title_tokens(title):
    """Normalize typography and known storefront suffixes, retaining game words."""
    title = SUFFIX.sub('', title.translate(str.maketrans('', '', '™®©℠')).strip())
    return re.findall(r'[^\W_]+', unicodedata.normalize('NFKC', title), re.UNICODE)


def normalized(title):
    """Canonical identity key; equivalent standalone Roman/Arabic numbers agree."""
    words = []
    for token in title_tokens(title):
        if token.upper() in ROMANS and (len(token) > 1 or token.isupper()):
            words.append(str(ROMANS[token.upper()]))
        elif token.isascii() and token.isdecimal():
            words.append(str(int(token)))
        else:
            words.append(token.casefold())
    return ' '.join(words)


def first_word(title):
    return next((word for word in normalized(title).split() if word not in ARTICLES), '')


def edition_conflicts(left, right):
    """Explicit distinct editions are different games for this catalogue."""
    a, b = (set(EDITION.findall(normalized(title))) for title in (left, right))
    return ['conflicting_title_editions'] if a != b else []


def identity_decision(left, right):
    """Return a generic match, unmatch, or manual-review decision, plus reasons."""
    conflicts = numeric_conflicts(left, right) + edition_conflicts(left, right)
    if conflicts:
        return 'different_game', conflicts
    a, b = normalized(left), normalized(right)
    if a and a == b:
        return 'same_game', []
    return 'manual_review', []


def group_ids(records):
    """Map all member IDs to stable shared keys, excluding conflicting App IDs.

    Singletons have no group. Membership is derived solely from current records,
    not saved reviewer decisions, store-specific IDs, or external requests.
    """
    buckets = defaultdict(list)
    for row in records:
        key = normalized(row['title'])
        if key:
            buckets[key].append(row)
    result, hashes = {}, {}
    for key, members in buckets.items():
        appids = {str(r.get('steam_appid', '')) for r in members if r.get('steam_appid')}
        if len(members) < 2 or len(appids) > 1:
            continue
        group = hashlib.sha256(key.encode('utf-8')).hexdigest()[:20]
        if group in hashes and hashes[group] != key:
            raise ValueError('Game group hash collision')
        hashes[group] = key
        for row in members:
            result[str(row['boosteroid_id'])] = group
    return result


def assign_groups(records):
    """Attach the compact group key to every catalogue row."""
    groups = group_ids(records)
    for row in records:
        row['game_group_id'] = groups.get(str(row['boosteroid_id']), '')
