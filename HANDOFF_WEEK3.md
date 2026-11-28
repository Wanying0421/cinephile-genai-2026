# Agent handoff and watchlist confirmation

The agent can use RAG for corpus questions and TMDB tools for movie data. Watchlist changes use a two-step workflow backed by SQLite.

1. The tool prepares a proposal and returns a `request_id` bound to the current session, action and movie. The agent returns `needs_confirmation=True` with the proposal.
2. The UI stores the returned `state` and displays the action and film.
3. After a user click, the UI calls `agent_answer("", level=selected_level, state=state, user_decision=decision)`, where `decision` is `"confirm"` or `"cancel"`. This is the Week 4 agent interface.
4. The application applies the matching stored request on confirmation or marks it cancelled. A changed action requires its own proposal. Requests are single-use and expire after ten minutes.

The confirmation callback belongs to the application. Keep the current conversation state across UI reruns and use a temporary database for evaluation. See [the SQLite contract](docs/week3-watchlist.md).

The Week 4 interface returns `steps`, `usage` and `latency_s` for UI display. Use Level 3 to enable the RAG reranker.
