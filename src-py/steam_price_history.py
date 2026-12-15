"""Versioned French Steam price observations and their public projection."""

import json
from pathlib import Path
import re


STEAM_APP = re.compile(r"https?://store\.steampowered\.com/(?:agecheck/)?app/([1-9][0-9]{0,9})(?=[/?#|\s]|$)", re.I)
APP_ID = re.compile(r"[1-9][0-9]{0,9}")
STATE_FILE = "state.json"
DATA_PATH = "data/steam-price-watch/state.json"


def valid_amounts(initial, final, discount):
    return (all(type(v) is int for v in (initial, final, discount))
            and 0 <= final <= initial <= 100_000_000 and 0 <= discount <= 100)


def valid_time(value):
    return type(value) is int and 0 < value <= 253402300799


def validate_points(points):
    if not isinstance(points, list) or not points:
        raise ValueError("Expected a nonempty Steam price timeline.")
    previous = 0
    for point in points:
        if not isinstance(point, list) or len(point) != 5:
            raise ValueError("Invalid Steam price observation.")
        observed, initial, final, discount, permanent_free = point
        if (not valid_time(observed) or observed <= previous or not valid_amounts(initial, final, discount)
                or type(permanent_free) is not bool or permanent_free and (initial or final or discount)):
            raise ValueError("Invalid or out-of-order Steam price observation.")
        previous = observed
    return points


def empty_state():
    return {"version": 1, "country": "FR", "currency": "EUR", "apps": {}, "free_checked": {}}


def load_state(path):
    if path is None:
        return empty_state()
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular Steam price state file.")
    state = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(state, dict) or set(state) != set(empty_state()) or type(state["version"]) is not int
            or state["version"] != 1 or state["country"] != "FR" or state["currency"] != "EUR"):
        raise ValueError("Expected version 1 French EUR Steam price state.")
    validate_public_history(state["apps"], None)
    checked = state["free_checked"]
    if not isinstance(checked, dict) or any(not APP_ID.fullmatch(key) or not valid_time(value)
                                           for key, value in checked.items()):
        raise ValueError("Invalid Steam free-status check cursors.")
    return state


def append_quote(apps, appid, observed, values):
    points = apps.setdefault(appid, [])
    previous = points[-1] if points else None
    if previous is not None and previous[1:] == list(values):
        return False
    point = [observed, *values]
    validate_points([previous, point] if previous is not None else [point])
    points.append(point)
    return True


def history_appid(row):
    """Track only the exact Steam offer, never a sibling storefront's price."""
    match = STEAM_APP.fullmatch(str(row.get("store_url", "")).rstrip("/"))
    if not row.get("steam_member") or row.get("content_type") in {"beta", "demo", "playtest"}:
        return None
    if match:
        return match[1]
    recovered = row.get("recovered_appid", "")
    return recovered if not row.get("store_url") and APP_ID.fullmatch(recovered) else None


def public_history(records, state):
    apps = state["apps"]
    allowed = {history_appid(row) for row in records if row.get("api_status") == "ok"}
    return {appid: apps[appid] for appid in sorted(allowed & apps.keys(), key=int)}


def validate_public_history(history, allowed):
    if not isinstance(history, dict):
        raise ValueError("Invalid public Steam price history.")
    for appid, points in history.items():
        if not APP_ID.fullmatch(appid) or allowed is not None and appid not in allowed:
            raise ValueError("Steam history does not belong to a catalogue offer.")
        validate_points(points)
