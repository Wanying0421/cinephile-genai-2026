import unittest
from unittest.mock import patch

from tools.registry import execute_tool


def saved(*ids):
    return {"ok": True, "error": None, "data": {"movies": [
        {"movie_id": i, "title": f"M{i}", "added_at": i} for i in ids]}}


def recs(*ids):
    return {"ok": True, "error": None, "data": {"movies": [{"movie_id": i} for i in ids]}}


class RecommendFromWatchlistTests(unittest.TestCase):
    def test_excludes_saved_and_ranks_shared_first(self):
        with patch("tools.registry.watchlist.list_watchlist", return_value=saved(1, 2)), \
             patch("tools.registry.tmdb.get_recommendations", side_effect=[recs(1, 8, 9), recs(9)]):
            out = execute_tool("recommend_from_watchlist", "{}")
        self.assertEqual([m["movie_id"] for m in out["data"]["movies"]], [9, 8])

    def test_empty_watchlist(self):
        with patch("tools.registry.watchlist.list_watchlist", return_value=saved()):
            out = execute_tool("recommend_from_watchlist", "{}")
        self.assertEqual(out["error"]["code"], "EMPTY_WATCHLIST")
