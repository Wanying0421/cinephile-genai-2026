"""Offline tests for the filter/recommendation tools, effects and registry dispatch."""
import os
import unittest
from unittest.mock import Mock, patch

from tools.registry import execute_tool
from tools.schemas import TOOL_EFFECTS, get_tool_effect
from tools.tmdb import discover_movies, get_recommendations, search_tv


def _response(payload):
    response = Mock(status_code=200, ok=True)
    response.json.return_value = payload
    return response


class NewTMDBToolsTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"TMDB_READ_TOKEN": "offline-test-token", "TMDB_API_KEY": ""})
        env.start(); self.addCleanup(env.stop)
        http = patch("tools.tmdb.requests.get")
        self.get = http.start(); self.addCleanup(http.stop)

    def test_invalid_filters_skip_network(self):
        cases = [
            lambda: discover_movies(),
            lambda: discover_movies(genre="space opera"),
            lambda: discover_movies(year_gte=2015, year_lte=2010),
            lambda: discover_movies(year_gte="2010"),
            lambda: discover_movies(min_rating=11),
            lambda: discover_movies(min_rating=True),
            lambda: discover_movies(person="  "),
            lambda: get_recommendations(0),
            lambda: search_tv(""),
            lambda: search_tv("Dark", first_air_year=17),
        ]
        for number, call in enumerate(cases):
            with self.subTest(case=number):
                self.assertEqual(call()["error"]["code"], "INVALID_ARGUMENT")
        self.get.assert_not_called()

    def test_discover_builds_filters(self):
        self.get.return_value = _response({"total_results": 1, "results": [
            {"id": 157336, "title": "Interstellar", "release_date": "2014-11-05",
             "vote_average": 8.4, "genre_ids": [12, 878]}]})
        result = discover_movies(genre="Sci-Fi", year_gte=2011, min_rating=7.5)
        self.assertTrue(result["ok"])
        params = self.get.call_args.kwargs["params"]
        self.assertEqual(params["with_genres"], 878)
        self.assertEqual(params["primary_release_date.gte"], "2011-01-01")
        self.assertEqual(params["vote_average.gte"], 7.5)
        self.assertIn("vote_count.gte", params)
        movie = result["data"]["movies"][0]
        self.assertEqual(movie["movie_id"], 157336)
        self.assertEqual(movie["genres"], ["Adventure", "Science Fiction"])

    def test_discover_resolves_person_first(self):
        self.get.side_effect = [
            _response({"results": [{"id": 525, "name": "Christopher Nolan"}]}),
            _response({"total_results": 0, "results": []}),
        ]
        result = discover_movies(person="Christopher Nolan", year_gte=2011)
        self.assertTrue(result["ok"])
        self.assertTrue(self.get.call_args_list[0].args[0].endswith("/search/person"))
        self.assertEqual(self.get.call_args_list[1].kwargs["params"]["with_people"], 525)
        self.assertEqual(result["data"]["filters"]["person"], "Christopher Nolan")

    def test_unknown_person(self):
        self.get.return_value = _response({"results": []})
        self.assertEqual(discover_movies(person="Nobody Xyz")["error"]["code"], "NOT_FOUND")

    def test_search_tv_and_recommendations(self):
        self.get.return_value = _response({"results": [
            {"id": 70523, "name": "Dark", "first_air_date": "2017-12-01", "overview": "x"}]})
        self.assertEqual(search_tv("Dark")["data"]["shows"][0]["tv_id"], 70523)
        self.get.return_value = _response({"results": [{"id": 1, "title": "A"}, "bad"]})
        self.assertEqual(len(get_recommendations(27205)["data"]["movies"]), 1)


class EffectsAndDispatchTests(unittest.TestCase):
    def test_only_watchlist_update_is_write(self):
        writes = {name for name, effect in TOOL_EFFECTS.items() if effect == "write"}
        self.assertEqual(writes, {"update_watchlist"})
        self.assertEqual(get_tool_effect("unknown_tool"), "write")   # fail safe

    def test_discover_dispatch_accepts_float_and_nulls(self):
        with patch("tools.registry.tmdb.discover_movies", return_value={"ok": True}) as discover:
            args = '{"genre":"drama","year_gte":null,"year_lte":2000,"min_rating":7.5,"person":null}'
            self.assertTrue(execute_tool("discover_movies", args)["ok"])
        discover.assert_called_once_with(genre="drama", year_gte=None, year_lte=2000, min_rating=7.5, person=None)

    def test_discover_rejects_bad_types(self):
        with patch("tools.registry.tmdb.discover_movies") as discover:
            for args in ({"genre": "drama"},  # missing required keys
                         {"genre": None, "year_gte": None, "year_lte": None, "min_rating": "7", "person": None},
                         {"genre": None, "year_gte": None, "year_lte": None, "min_rating": True, "person": None},
                         {"genre": None, "year_gte": None, "year_lte": None, "min_rating": 12, "person": None}):
                self.assertEqual(execute_tool("discover_movies", args)["error"]["code"], "INVALID_ARGUMENT")
            discover.assert_not_called()

    def test_rag_search_dispatch_and_rerank_flag(self):
        fake = {"answer": "x [a#0]", "citations": ["a#0"], "abstained": False, "usage": {}}
        with patch("level1.rag_answer", return_value=fake, create=True) as rag:
            out = execute_tool("rag_search", {"query": "plot of Inception"}, rerank=True)
        self.assertTrue(out["ok"])
        self.assertEqual(out["data"]["citations"], ["a#0"])
        rag.assert_called_once_with("plot of Inception", rerank=True)

    def test_rag_failure_becomes_tool_error(self):
        with patch("level1.rag_answer", side_effect=FileNotFoundError("index"), create=True):
            out = execute_tool("rag_search", {"query": "x"})
        self.assertEqual(out["error"]["code"], "RAG_ERROR")


if __name__ == "__main__":
    unittest.main()
