"""Deep module: resolve a slot's volatility band.

The casino platform exposes a native integer ``volatility`` (1..6, higher = more
volatile). Coverage is partial (~30-50% of games carry it), so this module fills
gaps without inventing data:

  1. native field        -> band         (source="native")
  2. cross-fill by identity (same slot id tagged on the other brand / collection)
                          -> band         (source="cross-fill")
  3. cross-fill by provider+title (same game, different id across brands)
                          -> band         (source="cross-fill-title")
  4. membership in the "high-volatility-slots" lobby collection
                          -> high         (source="collection")
  5. otherwise            -> unknown      (source="unknown")

External / AI-estimated volatility is intentionally out of scope.

The module is pure (no I/O) so it is unit-testable in isolation.
"""

import re

# Native score -> band. Tuned empirically: the platform's curated
# "High Volatility" collection skews to scores 4-6. Adjust here to recalibrate.
VOLATILITY_BANDS = [
    (1, 2, "low"),
    (3, 4, "medium"),
    (5, 6, "high"),
]

HIGH_VOLATILITY_COLLECTION = "high-volatility-slots"
BONUS_COLLECTION_MARKERS = ("bonus-wagering", "bonus-buy")
TOP_COLLECTION_MARKERS = ("top", "popular")

BANDS_ORDER = ["low", "medium", "high", "unknown"]


def band_for_score(score):
    """Map a native 1..6 score to a band, or None if out of range / not a number."""
    if score is None:
        return None
    try:
        score = int(score)
    except (TypeError, ValueError):
        return None
    for low, high, band in VOLATILITY_BANDS:
        if low <= score <= high:
            return band
    return None


def native_score(game):
    """Return the game's own valid 1..6 score, or None."""
    try:
        score = int(game.get("volatility"))
    except (TypeError, ValueError):
        return None
    return score if band_for_score(score) is not None else None


def _collections(game):
    return [str(item).lower() for item in (game.get("collections") or [])]


def _title_key(game):
    """A brand-independent key for the same game: provider + title, alphanumeric."""
    provider = re.sub(r"[^a-z0-9]+", "", str(game.get("provider") or "").lower())
    title = re.sub(r"[^a-z0-9]+", "", str(game.get("title") or "").lower())
    return f"{provider}|{title}" if title else None


def build_reference_index(games):
    """Build ``identity -> native score`` over every game that carries a score.

    Lets a game with a missing score borrow the real rating of the same slot
    seen on another brand or in another collection. Deterministic: keeps the
    highest score observed for an identity.
    """
    index = {}
    for game in games:
        identity = game.get("identity")
        score = native_score(game)
        if not identity or score is None:
            continue
        if identity not in index or score > index[identity]:
            index[identity] = score
    return index


def build_title_index(games):
    """Build ``provider|title -> native score`` so the same game tagged on one
    brand fills its twin on the other brand even when the two use different ids."""
    index = {}
    for game in games:
        key = _title_key(game)
        score = native_score(game)
        if not key or score is None:
            continue
        if key not in index or score > index[key]:
            index[key] = score
    return index


def resolve(game, reference_index=None, title_index=None, estimate=False):
    """Return ``{"band", "source", "score"}`` for a single game.

    With ``estimate=True``, a heuristic guess (source="estimated") is used as a
    last resort before "unknown" for slots with a clear mechanic signal.
    """
    reference_index = reference_index or {}
    title_index = title_index or {}

    score = native_score(game)
    if score is not None:
        return {"band": band_for_score(score), "source": "native", "score": score}

    identity = game.get("identity")
    if identity and identity in reference_index:
        score = reference_index[identity]
        return {"band": band_for_score(score), "source": "cross-fill", "score": score}

    key = _title_key(game)
    if key and key in title_index:
        score = title_index[key]
        return {"band": band_for_score(score), "source": "cross-fill-title", "score": score}

    if HIGH_VOLATILITY_COLLECTION in _collections(game):
        return {"band": "high", "source": "collection", "score": None}

    if estimate:
        guess = estimate_band(game)
        if guess:
            return {"band": guess, "source": "estimated", "score": None}

    return {"band": "unknown", "source": "unknown", "score": None}


def is_bonus_game(game):
    """True if the slot sits in a bonus-wagering / bonus-buy lobby collection."""
    cols = _collections(game)
    return any(marker in col for col in cols for marker in BONUS_COLLECTION_MARKERS)


def is_top_game(game):
    """True if the slot sits in a TOP / Popular lobby collection."""
    cols = _collections(game)
    return any(marker in col for col in cols for marker in TOP_COLLECTION_MARKERS)


# --- Volatility estimation (heuristic, marked "estimated") -------------------
# Volatility is NOT a property of live/table games, so they are excluded.
NON_SLOT_MARKERS = (
    "live", "table", "blackjack", "roulette", "baccarat", "poker",
    "game-show", "game show", "dice", "sportsbook", "bingo", "keno",
)

# Mechanic keywords that strongly imply high variance.
HIGH_ESTIMATE_KEYWORDS = (
    "hold and win", "hold the spin", "hold & win", "holdandwin", "hold-and-win",
    "coin", "bonanza", "megaways", "megapays", "crash", "aviator", "avix",
    "plinko", "rocket", "spaceman", "drops", "money link", "cash link",
    "inferno", "blaze", "wildfire", "bonus buy", "buy bonus", "buy feature",
    "gates of", "sweet bonanza", "wanted", "dead", "fang",
)
# Keywords that imply a calmer, classic medium profile.
MEDIUM_ESTIMATE_KEYWORDS = (
    "classic", "fruit", "hot", "joker", "lucky", "777", "diamond", "book",
    "gold", "cherry", "bells", "bar", "sevens",
)


def is_slot(game):
    """False for live-casino / table games where volatility does not apply."""
    haystack = " ".join(
        [str(game.get("category_label") or ""), str(game.get("category") or "")]
        + _collections(game)
    ).lower()
    return not any(marker in haystack for marker in NON_SLOT_MARKERS)


def estimate_band(game):
    """Estimate a band from the game's name/mechanic. Returns a band or None.

    Conservative: only returns a guess when a clear mechanic keyword is present,
    otherwise None (stays unknown rather than inventing a rating). Never applies
    to non-slots.
    """
    if not is_slot(game):
        return None
    text = f"{game.get('title') or ''} {game.get('provider') or ''}".lower()
    if any(keyword in text for keyword in HIGH_ESTIMATE_KEYWORDS):
        return "high"
    if any(keyword in text for keyword in MEDIUM_ESTIMATE_KEYWORDS):
        return "medium"
    return None


def summarize_mix(games, reference_index=None, predicate=None, title_index=None, estimate=False):
    """Counts + percentages per band over ``games`` (optionally filtered).

    Returns ``{"total", "counts": {band: n}, "percentages": {band: pct}}``.
    """
    if reference_index is None:
        reference_index = build_reference_index(games)
    if title_index is None:
        title_index = build_title_index(games)
    selected = [g for g in games if predicate is None or predicate(g)]
    counts = {band: 0 for band in BANDS_ORDER}
    for game in selected:
        band = resolve(game, reference_index, title_index, estimate)["band"]
        counts[band] = counts.get(band, 0) + 1
    total = len(selected)
    percentages = {
        band: (round(counts[band] * 100 / total, 1) if total else 0.0)
        for band in BANDS_ORDER
    }
    return {"total": total, "counts": counts, "percentages": percentages}
