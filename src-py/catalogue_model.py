"""Resolve compact game membership and shared Steam metadata without changing entries."""

from collections import Counter
import re
from urllib.parse import urlsplit

SAFE_COVER_HOSTS = {'shared.akamai.steamstatic.com', 'shared.fastly.steamstatic.com',
                    'cdn.akamai.steamstatic.com', 'cdn.cloudflare.steamstatic.com',
                    'cdn.fastly.steamstatic.com', 'steamcdn-a.akamaihd.net'}

SHARED_FIELDS = (
    "short_description", "long_description", "cover_image", "developer", "publisher",
    "steam_genres", "steam_tags", "content_warnings", "metacritic_score",
    "recommendations_count", "release_date", "content_type", "dlc_count",
    "coming_soon", "steam_categories", "age_rating", "controller_support",
    "single_player", "multiplayer", "coop", "pvp", "local_multiplayer",
    "online_multiplayer", "split_screen",
)
UNKNOWN = {"", "unknown", "n/a", "none", "-"}
APP_PATH = re.compile(r"^/app/([1-9][0-9]*)/?$")


def safe_cover(url, appid):
    """Accept only known HTTPS Steam header URLs for the exact donor app."""
    try:
        p = urlsplit(url)
        return (p.scheme == 'https' and p.hostname in SAFE_COVER_HOSTS and
                p.username is None and p.password is None and p.port is None and
                not p.fragment and
                bool(re.fullmatch(r'/(?:store_item_assets/)?steam/apps/' +
                                  re.escape(appid) + r'/(?:[a-fA-F0-9]+/)?header(?:_alt_assets_[0-9]+)?\.(?:jpg|jpeg|png)', p.path)) and
                bool(re.fullmatch(r'(?:t=[0-9]+)?', p.query)))
    except ValueError:
        return False


def missing(value):
    """Treat explicit unknown placeholders as missing, but retain zero."""
    return value.strip().casefold() in UNKNOWN


def source_appid(row):
    """Read the exact canonical Steam store App ID already present in an entry."""
    recovered = row.get("recovered_appid", "")
    if re.fullmatch(r"[1-9][0-9]*", recovered):
        return recovered
    try:
        p = urlsplit(row["store_url"])
        match = APP_PATH.fullmatch(p.path)
        if (p.scheme == "https" and p.hostname == "store.steampowered.com"
                and p.username is None and p.password is None and p.port is None
                and match):
            return match.group(1)
    except ValueError:
        pass
    return ""


def usable(row, field):
    """Check individual shared fields; never infer or fetch missing metadata."""
    value = row[field]
    if missing(value):
        return False
    if field == "cover_image":
        appid = source_appid(row)
        return bool(appid and safe_cover(value, appid))
    if field in {"metacritic_score", "recommendations_count", "dlc_count"}:
        return (value.isascii() and value.isdecimal()
                and (field != "metacritic_score" or int(value) <= 100))
    if field in {"coming_soon", "single_player", "multiplayer", "coop", "pvp",
                 "local_multiplayer", "online_multiplayer", "split_screen"}:
        return value in {"true", "false"}
    return True


def member_groups(records):
    """Build ordered groups using the authoritative existing keys."""
    groups = {}
    for i, row in enumerate(records):
        key = ("group", row["game_group_id"]) if row["game_group_id"] else ("entry", i)
        groups.setdefault(key, []).append(i)
    for members in groups.values():
        members.sort(key=lambda i: (records[i]["steam_member"],
                                   int(records[i]["boosteroid_id"])), reverse=True)
    return list(groups.values())


def resolve_games(records):
    """Return positional game records and coverage metrics; no identity recheck."""
    games, gained, unavailable, retained, conflicts = [], Counter(), Counter(), Counter(), Counter()
    mixed = potential = improved = improved_games = 0
    for members in member_groups(records):
        donors = [i for i in members if records[i]["steam_member"]]
        targets = [i for i in members if not records[i]["steam_member"]]
        if donors and targets:
            mixed += 1
            potential += len(targets)
        # A failed cache lookup is not a metadata source. The existing group
        # establishes identity; source App ID/type checks establish field quality.
        eligible = [i for i in donors if records[i].get("api_status") == "ok"
                    and records[i]["content_type"] == "game"
                    and source_appid(records[i]) == records[i].get("steam_appid")
                    and source_appid(records[i])]
        sources = []
        if len(members) > 1:
            for field in SHARED_FIELDS:
                candidates = [i for i in eligible if usable(records[i], field)]
                source = candidates[0] if candidates else -1
                sources.append(source)
                if len({records[i][field] for i in candidates}) > 1:
                    conflicts[field] += 1
        if not any(i >= 0 for i in sources):
            sources = []
        games.append([members, members[0], sources])
        improved_group = False
        if donors:
            for i in targets:
                improved_entry = False
                for field, source in zip(SHARED_FIELDS, sources or [-1] * len(SHARED_FIELDS)):
                    if not missing(records[i][field]):
                        retained[field] += 1
                    elif source >= 0:
                        gained[field] += 1
                        improved_entry = True
                    else:
                        unavailable[field] += 1
                if improved_entry:
                    improved += 1
                    improved_group = True
        improved_games += improved_group
    # The three categories are disjoint and exhaustive for each mixed-group
    # non-Steam entry; unavailable means still missing after sharing.
    if any(gained[field] + retained[field] + unavailable[field] != potential
           for field in SHARED_FIELDS):
        raise ValueError("Inconsistent shared metadata coverage.")
    metrics = {
        "games": len(games),
        "mixed_steam_groups": mixed,
        "non_steam_grouped_with_steam": potential,
        "non_steam_entries_gaining_metadata": improved,
        "games_gaining_metadata": improved_games,
        "non_steam_grouped_without_gains": potential - improved,
        "shared_field_gains": {field: gained[field] for field in SHARED_FIELDS},
        "shared_field_retained": {field: retained[field] for field in SHARED_FIELDS},
        "shared_field_unavailable": {field: unavailable[field] for field in SHARED_FIELDS},
        "shared_field_source_conflicts": dict(sorted(conflicts.items())),
    }
    return games, metrics


def validate_games(records, games):
    """Validate all game indices, membership, ordering and public source fields."""
    if not isinstance(games, list):
        raise ValueError("Invalid game records.")
    expected = member_groups(records)
    if len(games) != len(expected):
        raise ValueError("Invalid game membership.")
    for game, members in zip(games, expected):
        if (not isinstance(game, list) or len(game) != 3
                or not isinstance(game[0], list)
                or any(type(i) is not int for i in game[0])
                or game[0] != members or type(game[1]) is not int
                or game[1] != members[0] or not isinstance(game[2], list)
                or len(game[2]) not in (0, len(SHARED_FIELDS))):
            raise ValueError("Invalid game membership or metadata references.")
        for field, index in zip(SHARED_FIELDS, game[2]):
            if type(index) is not int:
                raise ValueError("Invalid metadata reference.")
            if index == -1:
                continue
            if (len(members) < 2 or index not in members
                    or not records[index]["steam_member"]
                    or records[index]["content_type"] != "game"
                    or not source_appid(records[index])
                    or not usable(records[index], field)):
                raise ValueError("Invalid shared metadata source.")
