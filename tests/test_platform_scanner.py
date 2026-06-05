"""Unit tests for the PlatformScanner deep module (no network).

``fetch_brand`` takes an injected ``get_json`` so we can drive it from a small
fixture that mimics the real winlion.com / only1.win API shapes.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import platform_scanner as ps


COLLECTIONS = {
    "data": [
        {"id": "c-top", "identity": "top-games", "name": "TOP Games"},
        {"id": "c-hv", "identity": "high-volatility-slots", "name": "High Volatility"},
        {"id": "c-bonus", "identity": "bonus-wagering-slots", "name": "Bonus Wagering"},
        {"id": "c-hidden", "identity": "secret", "name": "Hidden", "isHidden": True},
        {"id": "c-noise", "identity": "weekly-slots-race", "name": "Slots Race"},
    ]
}

GAMES_BY_COLLECTION = {
    "c-top": {
        "data": [
            {
                "identity": "play-n-go-tomb-of-gold-ii",
                "name": "Tomb of Gold II",
                "volatility": 5,
                "provider": {"id": "p1", "identity": "play-n-go", "name": "Play'n GO"},
                "collections": [{"identity": "top-games"}, {"identity": "all-games"}],
                "isBonusWagering": False,
            },
            {
                "identity": "spribe-aviator",
                "name": "Aviator",
                "volatility": None,  # missing -> should be cross-fillable elsewhere
                "provider": {"identity": "spribe", "name": "Spribe"},
                "collections": [{"identity": "top-games"}],
                "isBonusWagering": True,
            },
        ]
    },
    "c-hv": {
        "data": [
            {
                "identity": "spribe-aviator",
                "name": "Aviator",
                "volatility": 6,  # same slot, now tagged -> feeds the reference index
                "provider": {"identity": "spribe", "name": "Spribe"},
                "collections": [{"identity": "high-volatility-slots"}],
            }
        ]
    },
    "c-bonus": {"data": []},
}


def fake_get_json(url):
    if url.endswith("/api/game/collections"):
        return COLLECTIONS, None
    for collection_id, payload in GAMES_BY_COLLECTION.items():
        if f"collectionId[]={collection_id}" in url:
            return payload, None
    return {"data": []}, None


BRAND = {"competitor": "WinLion", "base": "https://winlion.com", "site_url": "https://winlion.com/"}


class SelectCollections(unittest.TestCase):
    def test_skips_hidden_and_noisy(self):
        chosen = ps.select_collections(COLLECTIONS["data"])
        identities = [c["identity"] for c in chosen]
        self.assertIn("top-games", identities)
        self.assertIn("high-volatility-slots", identities)
        self.assertIn("bonus-wagering-slots", identities)
        self.assertNotIn("secret", identities)        # hidden
        self.assertNotIn("weekly-slots-race", identities)  # noisy

    def test_respects_cap(self):
        chosen = ps.select_collections(COLLECTIONS["data"], cap=1)
        self.assertEqual(len(chosen), 1)


class NormalizeGame(unittest.TestCase):
    def test_flattens_core_fields(self):
        raw = GAMES_BY_COLLECTION["c-top"]["data"][0]
        flat = ps.normalize_game(raw, 3, "top-games", "TOP Games")
        self.assertEqual(flat["title"], "Tomb of Gold II")
        self.assertEqual(flat["provider"], "Play'n GO")
        self.assertEqual(flat["volatility"], 5)
        self.assertEqual(flat["position"], 3)
        self.assertIn("top-games", flat["collections"])

    def test_bonus_wagering_flag_becomes_collection_tag(self):
        raw = GAMES_BY_COLLECTION["c-top"]["data"][1]  # isBonusWagering True, no bonus collection
        flat = ps.normalize_game(raw, 1, "top-games", "TOP Games")
        self.assertTrue(any("bonus-wagering" in c for c in flat["collections"]))

    def test_missing_volatility_is_none(self):
        raw = GAMES_BY_COLLECTION["c-top"]["data"][1]
        flat = ps.normalize_game(raw, 1, "top-games", "TOP Games")
        self.assertIsNone(flat["volatility"])


class FetchBrand(unittest.TestCase):
    def test_scans_selected_collections(self):
        competitor = ps.fetch_brand(fake_get_json, BRAND, "CA")
        self.assertEqual(competitor["competitor"], "WinLion")
        self.assertEqual(competitor["status"], "ok")
        titles = [g["title"] for g in competitor["games"]]
        self.assertIn("Tomb of Gold II", titles)
        self.assertIn("Aviator", titles)

    def test_url_contains_country_param(self):
        captured = []

        def spy(url):
            captured.append(url)
            return fake_get_json(url)

        ps.fetch_brand(spy, BRAND, "CA")
        game_urls = [u for u in captured if "/api/game/games" in u]
        self.assertTrue(game_urls)
        self.assertTrue(all("countries[]=CA" in u for u in game_urls))

    def test_handles_errors_gracefully(self):
        def broken(url):
            return None, "HTTP 500"

        competitor = ps.fetch_brand(broken, BRAND, "CA")
        self.assertEqual(competitor["games"], [])
        self.assertEqual(competitor["status"], "partial")
        self.assertTrue(competitor["errors"])


if __name__ == "__main__":
    unittest.main()
