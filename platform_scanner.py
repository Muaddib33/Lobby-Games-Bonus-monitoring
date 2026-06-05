"""Deep module: scan an OnlyWin-style casino lobby for one geo.

WinLion (TurboStars backend) and OnlyWin (SoftSwiss backend) run different
platforms, but expose an identical *public* games API:

    GET {base}/api/game/collections          -> {"data": [{id, identity, name}]}
    GET {base}/api/game/games?collectionId[]={id}&countries[]={CC}&perPage=N
                                              -> {"data": [game, ...]}

Each game carries a native ``volatility`` (1..6), a ``provider`` object and the
list of ``collections`` it belongs to. No auth and no proxy are required; the geo
is selected by the ``countries[]`` query parameter.

The network call is injected (``get_json``) so parsing/selection/normalisation
are unit-testable on fixtures without hitting the network.
"""

import urllib.parse

# Brands to scan per geo. Same competitor names as the seed data where they overlap.
BRANDS = {
    "CA": [
        {"competitor": "WinLion", "base": "https://winlion.com", "site_url": "https://winlion.com/"},
        {"competitor": "OnlyWin", "base": "https://only1.win", "site_url": "https://only1.win/"},
    ],
}

# Lobby collections we care about, matched by substring against the collection
# identity, in priority order. Shelf collections come first (they give a game its
# primary category label); volatility/bonus collections are still scanned and
# merged into each game's collection set for the volatility cuts.
# Substrings are matched loosely so they catch both brands' naming, e.g. WinLion
# "top-games" and OnlyWin "top" / "au-top". Feature-critical shelves first.
# Slot shelves only — this is a slot-analysis tool, so live-casino and table
# games (where volatility is N/A) are intentionally not scanned.
TARGET_COLLECTION_HINTS = [
    "top",
    "popular",
    "new",
    "all-slots",
    "high-volatility",
    "bonus-wagering",
    "bonus-buy",
    "jackpot",
    "megaways",
    "hold-and-win",
    "classic",
    "fruit",
]

# Collections that are promotions / churn, not a stable lobby shelf.
NOISY_COLLECTION_MARKERS = (
    "tournament", "race", "quest", "search", "reskin",
    "test", "drops", "leaderboard", "calendar", "points",
)

# Minimal category -> canonical mapping (mirrors app.py grouping needs).
CANONICAL_RULES = [
    ("bonus_buy", ["bonus-buy", "bonus buy"]),
    ("new", ["new"]),
    ("top", ["top", "popular", "hot"]),
    ("jackpot", ["jackpot"]),
    ("megaways", ["megaways"]),
    ("live", ["live", "roulette", "blackjack", "baccarat", "game-show"]),
    ("table", ["table"]),
    ("slots", ["slot", "high-volatility"]),
]


def canonical_for(*texts):
    haystack = " ".join(str(t or "") for t in texts).lower().replace("_", "-")
    for canonical, needles in CANONICAL_RULES:
        if any(needle in haystack for needle in needles):
            return canonical
    return "other"


def _is_noisy(identity, name):
    text = f"{identity} {name}".lower()
    return any(marker in text for marker in NOISY_COLLECTION_MARKERS)


def select_collections(raw_collections, cap=16):
    """Pick ONE lobby collection per concept hint, in priority order.

    One-per-hint keeps the shelves distinct (TOP, Popular, New, ...) instead of
    grabbing three flavours of "top". ``live`` is kept out of the slot shelves.
    """
    items = []
    for raw in raw_collections or []:
        identity = (raw.get("identity") or raw.get("id") or "").strip()
        if not identity or raw.get("isHidden"):
            continue
        items.append(
            {
                "id": raw.get("id"),
                "identity": identity,
                "name": (raw.get("name") or identity).strip(),
            }
        )

    chosen = []
    seen = set()
    for hint in TARGET_COLLECTION_HINTS:
        for item in items:
            identity = item["identity"].lower()
            if item["identity"] in seen or _is_noisy(item["identity"], item["name"]):
                continue
            if hint != "live" and "live" in identity:
                continue  # keep live-casino shelves out of the slot concepts
            if hint in identity:
                chosen.append(item)
                seen.add(item["identity"])
                break  # one collection per concept
        if len(chosen) >= cap:
            break
    return chosen


def normalize_game(raw, position, category_identity, category_label):
    """Flatten one raw API game into the snapshot game shape used by ingest."""
    provider = raw.get("provider") or {}
    if isinstance(provider, dict):
        provider_name = provider.get("name") or provider.get("identity") or ""
        provider_id = provider.get("identity") or provider.get("id") or ""
        blocked = provider.get("blockedCountries") or []
    else:
        provider_name = provider or ""
        provider_id = provider or ""
        blocked = []

    collections = []
    for col in raw.get("collections") or []:
        identity = col.get("identity") or col.get("name") if isinstance(col, dict) else col
        if identity:
            collections.append(identity)
    # Preserve the native bonus-wagering signal as a collection tag so bonus
    # detection survives into the database.
    if raw.get("isBonusWagering") and not any("bonus-wagering" in str(c).lower() for c in collections):
        collections.append("bonus-wagering-slots")

    image_url = ""
    images = raw.get("images") or {}
    if isinstance(images, dict):
        for key in ("200x300", "200x200"):
            if isinstance(images.get(key), dict):
                image_url = images[key].get("1x") or images[key].get("2x") or ""
                break

    try:
        volatility = int(raw.get("volatility"))
    except (TypeError, ValueError):
        volatility = None

    return {
        "position": position,
        "category": category_identity,
        "category_label": category_label,
        "category_canonical": canonical_for(category_identity, category_label),
        "title": raw.get("name") or raw.get("title") or "",
        "provider": provider_name,
        "provider_id": provider_id,
        "identity": raw.get("identity") or raw.get("identifier") or "",
        "seo_title": "",
        "is_geo_available": raw.get("is_geo_available"),
        "provider_blocked_countries": blocked,
        "collections": collections,
        "image_url": image_url,
        "volatility": volatility,
    }


def _games_url(base, collection_id, geo_code, per_page):
    query = (
        f"collectionId[]={urllib.parse.quote(str(collection_id))}"
        f"&countries[]={urllib.parse.quote(geo_code)}"
        f"&perPage={int(per_page)}&sortBy=default&sortOrder=asc"
    )
    return f"{base}/api/game/games?{query}"


def fetch_brand(get_json, brand, geo_code, per_page=24, cap=16):
    """Scan one brand for one geo.

    ``get_json(url)`` must return ``(parsed_dict_or_None, error_or_None)``.
    Returns a competitor dict in the snapshot format.
    """
    base = brand["base"].rstrip("/")
    errors = []

    collections_resp, col_err = get_json(f"{base}/api/game/collections")
    if col_err:
        errors.append(f"collections: {col_err}")
    raw_collections = (collections_resp or {}).get("data", []) if collections_resp else []
    selected = select_collections(raw_collections, cap=cap)

    # De-duplicate games by identity across collections: the same slot appears in
    # many shelves, so we keep one row per game and merge the collections it sits
    # in (needed for the bonus / top / high-volatility volatility cuts).
    games_by_identity = {}
    order = []
    for category in selected:
        resp, err = get_json(_games_url(base, category["id"], geo_code, per_page))
        if err:
            errors.append(f"{category['identity']}: {err}")
            continue
        for raw_game in (resp or {}).get("data", []) if resp else []:
            flat = normalize_game(raw_game, 0, category["identity"], category["name"])
            key = flat["identity"] or f"{flat['provider']}::{flat['title']}"
            if key in games_by_identity:
                existing = games_by_identity[key]
                for collection in flat["collections"]:
                    if collection not in existing["collections"]:
                        existing["collections"].append(collection)
                if existing["volatility"] is None and flat["volatility"] is not None:
                    existing["volatility"] = flat["volatility"]
            else:
                flat["identity"] = key
                games_by_identity[key] = flat
                order.append(key)

    all_games = []
    for position, key in enumerate(order, start=1):
        game = games_by_identity[key]
        game["position"] = position
        all_games.append(game)

    return {
        "competitor": brand["competitor"],
        "site_url": brand["site_url"],
        "status": "ok" if all_games else "partial",
        "errors": errors,
        "detected": {"lobby_categories": len(selected)},
        "collections": [
            {"id": c["id"], "identity": c["identity"], "title": c["name"]} for c in selected
        ],
        "games": all_games,
    }


def scan_geo(get_json, geo_code, per_page=24, cap=16):
    """Scan every configured brand for ``geo_code`` -> list of competitor dicts."""
    brands = BRANDS.get(geo_code, [])
    return [fetch_brand(get_json, brand, geo_code, per_page=per_page, cap=cap) for brand in brands]
