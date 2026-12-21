"""Read-only adapter for Microsoft's public French PC catalogue.

Display Catalog and autosuggest are not a supported price feed. Keep their
wire formats here; callers never publish a raw response or assume all games
can be found through search.
"""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime
from decimal import Decimal
import json
import re
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from game_identity import normalized, numeric_conflicts


PRODUCT_URL = "https://displaycatalog.mp.microsoft.com/v7.0/products"
SEARCH_URL = "https://displaycatalog.mp.microsoft.com/v7.0/productFamilies/autosuggest"
PC_INDEX_URL = "https://catalog.gamepass.com/sigls/v2"
PC_COLLECTION = "fdd9e2a7-0fee-49f6-ad69-4354098401ff"
STORE_ID = re.compile(r"[A-Z0-9]{12}")
STORE_PATH = re.compile(r"/(?:(?:games/)?store/|store/game/)(?:[^/]+/)?([A-Z0-9]{12})(?=/|$)", re.I)
PLATFORM = re.compile(
    r"(?:(?:for|pour) )?(?:(?:pc|win|windows(?: 10| 11)?)(?: edition| version)?|"
    r"xbox|microsoft store|windows store)"
)
STANDALONE_PLATFORM = re.compile(
    r"(?:\s*[-–—:]\s*(?:pc|win|windows(?: 10| 11)?(?: edition| version)?|pc edition)"
    r"|\s+(?:(?:for|pour) windows(?: 10| 11)?|windows(?: 10| 11| edition| version)?|pc edition))\s*$",
    re.I,
)
STANDARD = ("standard edition", "édition standard", "edition standard")
PREVIEW = re.compile(r" (?:gam(?:e|ing) preview|aperçu|early access)$")
NON_PURCHASE_GAME = re.compile(r"\b(?:playtest|beta|bêta|demo|démo|trial)\b")
PACK = re.compile(r"\b(?:bundle|pack|collection|trilogy|trilogie|lot|coffret)\b")
MAX_CENTS = 100_000_000
BATCH_SIZE = 20


def direct_ids(links):
    ids = set()
    for link in links.split("|"):
        try:
            u = urlsplit(link.strip())
            host = u.hostname
        except ValueError:
            continue
        if u.scheme != "https":
            continue
        raw = ""
        if host in {"xbox.com", "www.xbox.com"}:
            match = STORE_PATH.search(u.path)
            raw = match.group(1) if match else ""
        elif host == "apps.microsoft.com" and "/detail/" in u.path.lower():
            raw = u.path.rstrip("/").rsplit("/", 1)[-1]
        elif host in {"microsoft.com", "www.microsoft.com"} and u.path.lower() == "/store/apps":
            raw = next(iter(parse_qs(u.query).get("productid", ())), "")
        if STORE_ID.fullmatch(raw.upper()) and any(c.isdigit() for c in raw):
            ids.add(raw.upper())
    return sorted(ids)


def strip_platform(title):
    # Remove platform-only suffixes from the end without discarding editions
    # or statuses that precede them (e.g. "(Game Preview) (Xbox)").
    while suffix := re.search(r"\s*(?:\(([^()]*)\)|\|([^()|]*))\s*$", title):
        label = normalized(suffix.group(1) or suffix.group(2) or "")
        if not PLATFORM.fullmatch(label):
            break
        title = title[:suffix.start()]
    return STANDALONE_PLATFORM.sub("", title.rstrip(" -–—:"))


def title_key(title):
    return normalized(strip_platform(title))


def compatible_title(source, actual, *, allow_preview=False):
    """Match only the same game/edition or a genuinely bare Standard label."""
    a, b = title_key(source), title_key(actual)
    if allow_preview:
        a, b = PREVIEW.sub("", a), PREVIEW.sub("", b)
    if not a or not b or any(NON_PURCHASE_GAME.search(key) or PREVIEW.search(key) for key in (a, b)):
        return False
    # A two-game compound can otherwise collide with punctuation-normalized
    # single-game titles. Exact named compounds are separate catalogue entries.
    if ("+" in source) != ("+" in actual):
        return False
    if a == b:
        return True
    # An edition-named source must not silently become another edition.
    explicit = re.compile(
        r"\b(?:edition|édition|legacy|enhanced|remaster(?:ed)?|remake|bundle|pack|"
        r"ultimate|deluxe|limited|goty|anniversary|definitive|director s cut)\b"
    )
    return not explicit.search(a) and any(
        b == f"{a} {label}" or b == f"{label} {a}" for label in STANDARD
    )


def request_json(endpoint, params, limit):
    query = urlencode(params)
    req = Request(f"{endpoint}?{query}", headers={
        "Accept": "application/json", "User-Agent": "BoosteroidCatalogueXboxPriceRefresh/1.0",
    })
    with urlopen(req, timeout=15) as response:
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Microsoft catalogue response exceeded the size limit")
    return json.loads(raw, parse_float=Decimal)


def products(ids):
    if not 0 < len(ids) <= BATCH_SIZE or not all(STORE_ID.fullmatch(i) for i in ids):
        raise ValueError("Expected up to twenty valid Microsoft Store IDs")
    response = request_json(PRODUCT_URL, {
        "bigIds": ",".join(ids), "market": "FR", "languages": "fr-FR,en-US", "fieldsTemplate": "Details",
    }, 15 * 1024 * 1024)
    output = {}
    for product in response["Products"]:
        store_id = product["ProductId"]
        if store_id not in ids or store_id in output:
            raise ValueError("Unexpected or duplicate Microsoft Store product")
        output[store_id] = product
    return output


def search(title):
    cleaned = strip_platform(title).translate(str.maketrans("", "", "™®©℠")).strip()
    if not cleaned or len(cleaned) > 250:
        return []
    response = request_json(SEARCH_URL, {
        "query": cleaned, "market": "FR", "languages": "fr-FR",
        "platformdependencyname": "windows.desktop", "productFamilyNames": "Games", "topProducts": 10,
    }, 256 * 1024)
    return sorted({
        item["ProductId"] for family in response["Results"] for item in family["Products"]
        if item.get("Type") == "Game" and STORE_ID.fullmatch(item.get("ProductId", ""))
        and compatible_title(title, item.get("Title") or "", allow_preview=True)
    })


def pc_game_pass():
    response = request_json(PC_INDEX_URL, {
        "id": PC_COLLECTION, "market": "FR", "language": "fr-FR",
    }, 256 * 1024)
    ids = {row["id"].upper() for row in response if isinstance(row, dict)
           and isinstance(row.get("id"), str) and STORE_ID.fullmatch(row["id"].upper())}
    if not 0 < len(ids) <= 900:
        raise ValueError("Unexpected Microsoft PC Game Pass index size")
    return ids


def cents(value):
    if type(value) not in (int, Decimal):
        return None
    if not Decimal(value).is_finite() or not 0 <= value <= MAX_CENTS / 100:
        return None
    amount = Decimal(value) * 100
    return int(amount) if amount == amount.to_integral_value() else None


def game_product(product):
    return (product.get("ProductType") == "Game"
            and product.get("ProductKind", "Game") == "Game")


def product_titles(product):
    return [p["ProductTitle"] for p in product.get("LocalizedProperties") or ()
            if p.get("ProductTitle")]


def direct_product_title(source, actual):
    """The supplied product ID anchors translations, subtitles and paid previews."""
    a, b = title_key(source), title_key(actual)
    if not a or not b or any(NON_PURCHASE_GAME.search(key) for key in (a, b)):
        return False
    if compatible_title(source, actual, allow_preview=True):
        return True
    # Compare named compounds exactly; a direct link does not turn a pack into a game.
    return (not any("+" in title or PACK.search(title_key(title)) for title in (source, actual))
            and not numeric_conflicts(a, b))


def matches_product(target, product, discovered=False, *, allow_preview=False):
    if not game_product(product):
        return False
    if not discovered and product.get("ProductId") in target["ids"]:
        return any(direct_product_title(target["title"], name) for name in product_titles(product))
    return any(compatible_title(target["title"], name, allow_preview=allow_preview)
               for name in product_titles(product))


def active_pc_offer(availability, now):
    if not {"Purchase", "Browse"} <= set(availability.get("Actions") or ()):
        return False
    condition = availability.get("Conditions") or {}
    client = condition.get("ClientConditions") or {}
    if not any(item.get("PlatformName") == "Windows.Desktop"
               for item in client.get("AllowedPlatforms") or ()):
        return False
    try:
        start = datetime.fromisoformat(condition["StartDate"])
        end = datetime.fromisoformat(condition["EndDate"])
        return start <= now <= end
    except (KeyError, ValueError, TypeError):
        return False


def paid_pc_sku(entry, now):
    sku = entry["Sku"]
    props = sku.get("Properties") or {}
    if sku.get("SkuType", "full") != "full" or props.get("IsTrial") is not False:
        return False
    for availability in entry.get("Availabilities") or ():
        price = (availability.get("OrderManagementData") or {}).get("Price") or {}
        if price.get("CurrencyCode") == "EUR" and (cents(price.get("ListPrice")) or 0) > 0:
            if active_pc_offer(availability, now):
                return True
    return False

def bundle_component_ids(product, now):
    if not game_product(product):
        return set()
    return {item["BigId"] for entry in product.get("DisplaySkuAvailabilities") or ()
            if paid_pc_sku(entry, now)
            for item in (entry["Sku"].get("Properties") or {}).get("BundledSkus") or ()
            if STORE_ID.fullmatch(item.get("BigId") or "") and item["BigId"] != product.get("ProductId")}


def same_game_component(left, right):
    def key(title):
        return re.sub(r" (?:pc|win)$", "", title_key(title))
    return compatible_title(left, right, allow_preview=True) or key(left) == key(right)


def verified_bundle(product, bundled, components, now):
    if not bundled:
        return False
    for component in bundled:
        sid = component.get("BigId")
        child = product if sid == product.get("ProductId") else components.get(sid)
        if not child:
            return False
        if child.get("ProductKind") == "Durable":
            continue
        if not game_product(child):
            return False
        labels = product_titles(child)
        if any(same_game_component(a, b) for a in product_titles(product) for b in labels):
            continue
        # A non-primary, install-only launcher is not a second paid game.
        if (not component.get("IsPrimary") and labels and
                all(re.search(r"\b(?:launcher|lanceur)$", title_key(label)) for label in labels)
                and not any(paid_pc_sku(entry, now) for entry in child.get("DisplaySkuAvailabilities") or ())):
            continue
        return False
    return True


def quote(product, now, source_title="", *, linked=False, components=None):
    """Return a single verified purchase quote, or a conservative status."""
    if not game_product(product):
        return "not_game", None
    seen, offers = [], []
    complex_bundle = False
    for entry in product.get("DisplaySkuAvailabilities") or ():
        sku = entry["Sku"]
        props = sku.get("Properties") or {}
        if sku.get("SkuType", "full") != "full" or props.get("IsTrial") is not False:
            continue
        # A Standard sale sometimes wraps one primary base game SKU. A
        # multi-product bundle is not inferred to be a standalone game offer.
        bundled = props.get("BundledSkus") or []
        simple_bundle = (len(bundled) == 1 and bundled[0].get("IsPrimary") is True
                         and STORE_ID.fullmatch(bundled[0].get("BigId") or ""))
        primaries = sum(item.get("IsPrimary") is True for item in bundled)
        labels = product_titles(product)
        sku_labels = [p.get("SkuTitle") or "" for p in sku.get("LocalizedProperties") or ()]
        edition = re.compile(r"\b(?:edition|édition|legacy|enhanced|remaster(?:ed)?|definitive|goty|"
                             r"ultimate|deluxe|anniversary|trilogy|collection|bundle|pack)\b")
        marketed = sku_labels or labels
        # A named edition can include DLC as a legitimate purchase. Only count
        # it when its own title matches; never infer identity from child prices.
        named_edition = bool(source_title) and any(
            edition.search(title_key(label)) and compatible_title(source_title, label)
            for label in marketed
        )
        contents_known = bool(bundled) and components is not None and all(
            item.get("BigId") == product.get("ProductId") or components.get(item.get("BigId"))
            for item in bundled
        )
        # Extend the already verified Standard/single-primary paths without
        # requiring their separately marketed edition or platform child to
        # share the parent's exact title. Use child evidence for other bundles.
        bundle_safe = (simple_bundle or named_edition
                       or contents_known and verified_bundle(product, bundled, components, now))
        bundle_unsafe = bool(props.get("IsBundle") or bundled) and (primaries > 1 or not bundle_safe)
        # Some Microsoft products use multiple marketed SKUs under one game
        # product. If an explicit SKU title conflicts, do not quote it.
        sku_titles = [p.get("SkuTitle") or "" for p in sku.get("LocalizedProperties") or ()]
        generic = {*STANDARD, "standard", "full game", "jeu complet"}
        sku_titles = [t for t in sku_titles if t and normalized(t) not in generic]
        if source_title and sku_titles:
            source_match = any(compatible_title(source_title, t) for t in sku_titles)
            linked_match = linked and any(compatible_title(label, t, allow_preview=True)
                                          for label in labels for t in sku_titles)
            if not (source_match or linked_match):
                continue
        for availability in entry.get("Availabilities") or ():
            if not active_pc_offer(availability, now):
                continue
            price = (availability.get("OrderManagementData") or {}).get("Price") or {}
            if price.get("CurrencyCode") != "EUR":
                continue
            final, base = cents(price.get("ListPrice")), cents(price.get("MSRP"))
            if final is None or base is None or not 0 < final <= base:
                continue
            if bundle_unsafe:
                complex_bundle = True
                continue
            if (sku, availability) not in seen:
                seen.append((sku, availability))
                offers.append((sku.get("SkuId"), availability.get("AvailabilityId"), base, final))
    if complex_bundle or len(offers) > 1 or offers and not all(offers[0][:2]):
        return "ambiguous", None
    if not offers:
        return "no_purchase", None
    _, _, base, final = offers[0]
    return "accepted", [base, final, (100 * (base - final) + base // 2) // base, False]


def bounded_requests(items, request, workers):
    """Run a bounded rolling pool; stop submitting on the first failure."""
    completed, failures = {}, {}
    pending = {}
    items = iter(items)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while True:
            while not failures and len(pending) < workers:
                try:
                    item = next(items)
                except StopIteration:
                    break
                pending[pool.submit(request, item)] = item
            if not pending:
                return completed, failures
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                item = pending.pop(future)
                try:
                    completed[item] = future.result()
                except (OSError, ValueError, TypeError, KeyError) as exc:
                    failures[item] = f"{type(exc).__name__}: {exc}"
