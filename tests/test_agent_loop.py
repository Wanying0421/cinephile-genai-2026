"""Offline tests of the agent loop: confirmation gate, limits, errors, traces.

The LLM is replaced by a scripted fake (agent._chat) and TMDB by mocks, so no
API key or network is needed.
"""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import agent
import trace_logger
from tools.watchlist import list_watchlist

DETAILS = {"ok": True, "error": None, "data": {"movie_id": 27205, "title": "Inception"}}
DISCOVER = {"ok": True, "error": None, "data": {"filters": {}, "movies": [
    {"movie_id": 27205, "title": "Inception", "release_date": "2010-07-15"}]}}


def call(name, args, cid):
    return NS(id=cid, type="function", function=NS(name=name, arguments=json.dumps(args)))


def reply(content=None, calls=None, tokens=(100, 10)):
    message = NS(content=content, tool_calls=calls)
    return NS(choices=[NS(message=message)],
              usage=NS(prompt_tokens=tokens[0], completion_tokens=tokens[1]))


class AgentLoopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "watchlist.sqlite3"
        self.traces = Path(tmp.name) / "traces"
        for target, value in (("tools.watchlist.get_movie_details", DETAILS),
                              ("tools.registry.tmdb.get_movie_details", DETAILS),
                              ("tools.registry.tmdb.discover_movies", DISCOVER)):
            p = patch(target, return_value=value); p.start(); self.addCleanup(p.stop)
        self.sent = []   # copies of the messages the fake LLM received

    def script(self, *responses):
        queue = list(responses)

        def fake_chat(messages, tools):
            self.sent.append(json.loads(json.dumps(messages, default=str)))
            return queue.pop(0)
        p = patch("agent._chat", side_effect=fake_chat); p.start(); self.addCleanup(p.stop)

    def run_agent(self, query="", **kw):
        return agent.agent_answer(query, db_path=self.db, trace_dir=self.traces, **kw)

    def watchlist_ids(self):
        return [m["movie_id"] for m in list_watchlist(db_path=self.db)["data"]["movies"]]

    # ---------------------------------------------------------------- read
    def test_read_only_task_completes_and_is_traced(self):
        self.script(
            reply(calls=[call("discover_movies", {"genre": "sci-fi", "year_gte": 2011, "year_lte": None,
                                                  "min_rating": None, "person": None}, "c1")]),
            reply(content="Inception (source: https://www.themoviedb.org/movie/27205)"),
        )
        out = self.run_agent("Find sci-fi movies after 2010", test_id=7)
        self.assertEqual(out["stop_reason"], "completed")
        self.assertFalse(out["needs_confirmation"])
        self.assertEqual([s["tool"] for s in out["steps"] if s["type"] == "tool"], ["discover_movies"])
        self.assertEqual(out["usage"]["total_tokens"], 220)
        runs = trace_logger.read_runs(2, trace_dir=self.traces)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["test_id"], 7)
        self.assertEqual(runs[0]["steps"][1]["arguments"]["genre"], "sci-fi")
        self.assertNotIn("messages", out["state"])   # finished task is cleaned

    # --------------------------------------------------------------- write
    def test_write_waits_for_confirmation_then_applies_and_resumes(self):
        self.script(
            reply(calls=[call("update_watchlist", {"action": "add", "movie_id": 27205}, "w1")]),
            reply(content="Inception is now on your watchlist."),
        )
        first = self.run_agent("Add Inception to my watchlist")
        self.assertEqual(first["stop_reason"], "pending_confirmation")
        self.assertTrue(first["needs_confirmation"])
        self.assertEqual(first["pending_action"]["title"], "Inception")
        self.assertEqual(self.watchlist_ids(), [])          # nothing written yet

        second = self.run_agent(state=first["state"], user_decision="confirm")
        self.assertEqual(self.watchlist_ids(), [27205])
        self.assertEqual(second["stop_reason"], "completed")
        self.assertEqual(second["answer"], "Inception is now on your watchlist.")
        last_tool_msg = self.sent[-1][-1]
        self.assertEqual(last_tool_msg["role"], "tool")
        self.assertIn('"added"', last_tool_msg["content"])
        self.assertEqual(second["usage"]["total_tokens"], 220)   # cumulative over the task
        self.assertEqual(len(trace_logger.read_runs(2, trace_dir=self.traces)), 2)

    def test_cancel_leaves_watchlist_unchanged(self):
        self.script(reply(calls=[call("update_watchlist", {"action": "add", "movie_id": 27205}, "w1")]))
        first = self.run_agent("Add Inception")
        out = self.run_agent(state=first["state"], user_decision="cancel")
        self.assertEqual(out["stop_reason"], "cancelled")
        self.assertEqual(self.watchlist_ids(), [])

    def test_confirmation_cannot_be_replayed(self):
        self.script(reply(calls=[call("update_watchlist", {"action": "add", "movie_id": 27205}, "w1")]))
        first = self.run_agent("Add Inception")
        self.run_agent(state=first["state"], user_decision="confirm", resume_after_confirm=False)
        again = self.run_agent(state=first["state"], user_decision="confirm", resume_after_confirm=False)
        self.assertEqual(again["stop_reason"], "error")      # request already resolved

    def test_confirm_without_pending_action(self):
        out = self.run_agent(state={}, user_decision="confirm")
        self.assertEqual(out["stop_reason"], "error")

    def test_calls_after_a_pending_write_are_skipped(self):
        self.script(
            reply(calls=[call("update_watchlist", {"action": "add", "movie_id": 27205}, "w1"),
                         call("get_movie_details", {"movie_id": 27205}, "d1")]),
            reply(content="ok"),
        )
        first = self.run_agent("Add Inception and show details")
        self.assertEqual([s["tool"] for s in first["steps"] if s["type"] == "tool"], ["update_watchlist"])
        self.run_agent(state=first["state"], user_decision="confirm")
        tool_msgs = [m for m in self.sent[-1] if m["role"] == "tool"]
        self.assertEqual([m["tool_call_id"] for m in tool_msgs], ["w1", "d1"])   # every call answered
        self.assertIn("SKIPPED", tool_msgs[1]["content"])

    # -------------------------------------------------------------- errors
    def test_tool_errors_are_returned_to_the_model(self):
        self.script(
            reply(calls=[call("get_movie_details", {"movie_id": "abc"}, "e1"),
                         call("delete_everything", {}, "e2")]),
            reply(content="I don't know. The tools failed."),
        )
        out = self.run_agent("details?")
        self.assertEqual(out["stop_reason"], "completed")
        self.assertTrue(out["abstained"])
        tool_msgs = [m for m in self.sent[1] if m["role"] == "tool"]
        self.assertIn("INVALID_ARGUMENT", tool_msgs[0]["content"])
        self.assertIn("UNKNOWN_TOOL", tool_msgs[1]["content"])

    def test_llm_exception_stops_cleanly(self):
        with patch("agent._chat", side_effect=ConnectionError("down")):
            out = self.run_agent("hello")
        self.assertEqual(out["stop_reason"], "error")
        self.assertFalse(out["steps"][0]["ok"])

    # -------------------------------------------------------------- limits
    def test_step_limit(self):
        looping = [reply(calls=[call("get_movie_details", {"movie_id": 27205}, f"s{i}")])
                   for i in range(agent.MAX_STEPS + 2)]
        self.script(*looping)
        out = self.run_agent("loop forever")
        self.assertEqual(out["stop_reason"], "max_steps")
        self.assertEqual(len(self.sent), agent.MAX_STEPS)

    def test_token_limit(self):
        big = (agent.MAX_TOKENS, 0)
        self.script(reply(calls=[call("get_movie_details", {"movie_id": 27205}, "t1")], tokens=big),
                    reply(content="never reached"))
        out = self.run_agent("expensive")
        self.assertEqual(out["stop_reason"], "max_tokens")
        self.assertEqual(len(self.sent), 1)

    def test_invalid_level(self):
        with self.assertRaises(ValueError):
            agent.agent_answer("x", level=5)


if __name__ == "__main__":
    unittest.main()
