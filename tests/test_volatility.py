"""Unit tests for the VolatilityResolver deep module (no network)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import volatility as vol


def game(identity="g", volatility=None, collections=None):
    return {"identity": identity, "volatility": volatility, "collections": collections or []}


class BandMapping(unittest.TestCase):
    def test_scores_map_to_bands(self):
        self.assertEqual(vol.band_for_score(1), "low")
        self.assertEqual(vol.band_for_score(2), "low")
        self.assertEqual(vol.band_for_score(3), "medium")
        self.assertEqual(vol.band_for_score(4), "medium")
        self.assertEqual(vol.band_for_score(5), "high")
        self.assertEqual(vol.band_for_score(6), "high")

    def test_out_of_range_and_garbage(self):
        self.assertIsNone(vol.band_for_score(0))
        self.assertIsNone(vol.band_for_score(7))
        self.assertIsNone(vol.band_for_score(None))
        self.assertIsNone(vol.band_for_score("abc"))


class Resolve(unittest.TestCase):
    def test_native_field_wins(self):
        result = vol.resolve(game(volatility=5, collections=["all-games"]))
        self.assertEqual(result, {"band": "high", "source": "native", "score": 5})

    def test_native_beats_index_and_collection(self):
        # Even if the index/collection disagree, the game's own score is used.
        result = vol.resolve(
            game(identity="x", volatility=1, collections=["high-volatility-slots"]),
            {"x": 6},
        )
        self.assertEqual(result["band"], "low")
        self.assertEqual(result["source"], "native")

    def test_cross_fill_when_null(self):
        result = vol.resolve(game(identity="x", volatility=None), {"x": 6})
        self.assertEqual(result, {"band": "high", "source": "cross-fill", "score": 6})

    def test_cross_fill_beats_collection(self):
        result = vol.resolve(
            game(identity="x", volatility=None, collections=["high-volatility-slots"]),
            {"x": 1},
        )
        self.assertEqual(result["source"], "cross-fill")
        self.assertEqual(result["band"], "low")

    def test_cross_fill_by_title_when_ids_differ(self):
        # Same game, different brand ids -> matched by provider+title.
        winlion = {"identity": "3oaks-magic-clovers-oty", "provider": "3Oaks",
                   "title": "Magic Clovers", "volatility": 6, "collections": []}
        onlywin = {"identity": "ow-magic-clovers", "provider": "3Oaks",
                   "title": "Magic Clovers", "volatility": None, "collections": []}
        title_index = vol.build_title_index([winlion, onlywin])
        result = vol.resolve(onlywin, {}, title_index)
        self.assertEqual(result["band"], "high")
        self.assertEqual(result["source"], "cross-fill-title")

    def test_identity_cross_fill_beats_title(self):
        target = {"identity": "x", "provider": "p", "title": "t", "volatility": None}
        title_index = vol.build_title_index(
            [{"identity": "y", "provider": "p", "title": "t", "volatility": 6}]
        )
        result = vol.resolve(target, reference_index={"x": 2}, title_index=title_index)
        self.assertEqual(result["source"], "cross-fill")  # identity (low) wins over title (high)
        self.assertEqual(result["band"], "low")

    def test_collection_fallback(self):
        result = vol.resolve(game(volatility=None, collections=["high-volatility-slots"]))
        self.assertEqual(result, {"band": "high", "source": "collection", "score": None})

    def test_unknown(self):
        result = vol.resolve(game(volatility=None, collections=["all-games"]))
        self.assertEqual(result, {"band": "unknown", "source": "unknown", "score": None})

    def test_garbage_volatility_is_unknown(self):
        self.assertEqual(vol.resolve(game(volatility=99))["band"], "unknown")
        self.assertEqual(vol.resolve(game(volatility="x"))["band"], "unknown")


class ReferenceIndex(unittest.TestCase):
    def test_builds_only_from_scored_games(self):
        games = [
            game(identity="a", volatility=5),
            game(identity="b", volatility=None),
            game(identity="c", volatility="bad"),
        ]
        index = vol.build_reference_index(games)
        self.assertEqual(index, {"a": 5})

    def test_keeps_highest_score_for_duplicate_identity(self):
        games = [game(identity="a", volatility=3), game(identity="a", volatility=6)]
        self.assertEqual(vol.build_reference_index(games), {"a": 6})


class Predicates(unittest.TestCase):
    def test_is_bonus_game(self):
        self.assertTrue(vol.is_bonus_game(game(collections=["bonus-wagering-slots"])))
        self.assertTrue(vol.is_bonus_game(game(collections=["bonus-buy-slots"])))
        self.assertFalse(vol.is_bonus_game(game(collections=["all-games"])))

    def test_is_top_game(self):
        self.assertTrue(vol.is_top_game(game(collections=["top-games"])))
        self.assertTrue(vol.is_top_game(game(collections=["popular-games"])))
        self.assertFalse(vol.is_top_game(game(collections=["all-slots"])))


class Estimation(unittest.TestCase):
    def test_is_slot_excludes_live_and_table(self):
        self.assertFalse(vol.is_slot({"category_label": "Live Casino", "collections": []}))
        self.assertFalse(vol.is_slot({"title": "Blackjack Neo", "category_label": "Table Games", "collections": []}))
        self.assertTrue(vol.is_slot({"category_label": "TOP Games", "collections": ["all-slots"]}))

    def test_estimate_high_from_mechanic(self):
        self.assertEqual(vol.estimate_band({"title": "Coin Strike: Hold and Win", "provider": "Playson"}), "high")
        self.assertEqual(vol.estimate_band({"title": "Sweet Bonanza", "provider": "Pragmatic"}), "high")

    def test_estimate_medium_from_classic(self):
        self.assertEqual(vol.estimate_band({"title": "3 Super Hot Chillies", "provider": "3Oaks"}), "medium")

    def test_estimate_none_when_no_signal(self):
        self.assertIsNone(vol.estimate_band({"title": "Zzxqr Mystery", "provider": "Nobody"}))

    def test_estimate_skips_non_slots(self):
        self.assertIsNone(vol.estimate_band({"title": "Hold and Win Live", "category_label": "Live Casino", "collections": []}))

    def test_resolve_uses_estimate_only_when_enabled(self):
        game = {"identity": "x", "title": "Coin Bonanza", "provider": "p", "volatility": None, "collections": ["all-slots"]}
        self.assertEqual(vol.resolve(game)["source"], "unknown")
        self.assertEqual(vol.resolve(game, estimate=True)["source"], "estimated")
        self.assertEqual(vol.resolve(game, estimate=True)["band"], "high")


class SummarizeMix(unittest.TestCase):
    def setUp(self):
        self.games = [
            game(identity="a", volatility=1),
            game(identity="b", volatility=3),
            game(identity="c", volatility=5),
            game(identity="d", volatility=None, collections=["bonus-wagering-slots"]),
        ]

    def test_counts_and_percentages_sum_to_100(self):
        summary = vol.summarize_mix(self.games)
        self.assertEqual(summary["total"], 4)
        self.assertEqual(summary["counts"]["low"], 1)
        self.assertEqual(summary["counts"]["medium"], 1)
        self.assertEqual(summary["counts"]["high"], 1)
        self.assertEqual(summary["counts"]["unknown"], 1)
        self.assertAlmostEqual(sum(summary["percentages"].values()), 100.0, places=1)

    def test_bonus_filter(self):
        summary = vol.summarize_mix(self.games, predicate=vol.is_bonus_game)
        self.assertEqual(summary["total"], 1)

    def test_empty_is_safe(self):
        summary = vol.summarize_mix([])
        self.assertEqual(summary["total"], 0)
        self.assertEqual(summary["percentages"]["high"], 0.0)


if __name__ == "__main__":
    unittest.main()
