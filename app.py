"""Streamlit interface for the four Cinephile levels."""
import json
import secrets
from copy import deepcopy

import streamlit as st


def mock_agent_answer(query, level=2, state=None, user_decision=None, test_id=None):
    """Exercise the UI contract without API calls or writes to SQLite."""
    state = deepcopy(state or {})
    movies = state.setdefault("movies", [])
    pending = state.get("pending_action")
    citations, steps = [], []
    reason = "completed"
    abstained = False
    if user_decision and pending:
        state.pop("pending_action")
        if user_decision == "confirm":
            if not any(movie["movie_id"] == pending["movie_id"] for movie in movies):
                movies.append({"movie_id": pending["movie_id"], "title": pending["title"]})
            answer = "Added Inception to the demo watchlist."
        else:
            answer, reason = "Action cancelled.", "cancelled"
    elif level >= 2 and "inception" in query.lower() and "add" in query.lower():
        steps = [
            {"step": 1, "tool": "search_movies", "arguments": {"query": "Inception"},
             "tokens": 0, "duration_s": 0.01},
            {"step": 2, "tool": "update_watchlist", "arguments": {"action": "add", "movie_id": 27205},
             "tokens": 0, "duration_s": 0.01},
        ]
        state["pending_action"] = {
            "request_id": secrets.token_urlsafe(16), "action": "add",
            "movie_id": 27205, "title": "Inception",
        }
        answer, reason = "Add Inception to your watchlist?", "pending_confirmation"
    elif "inception" in query.lower() and any(word in query.lower() for word in ("plot", "about", "résumé")):
        answer = "Inception follows a thief who enters people's dreams to steal information."
        if level >= 1:
            citations = ["inception-2010#0"]
    else:
        answer, abstained = "I don't know.", True

    pending = state.get("pending_action")
    return {
        "answer": answer, "citations": citations, "abstained": abstained,
        "needs_confirmation": bool(pending), "pending_action": pending,
        "state": state, "steps": steps,
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "latency_s": 0.0, "stop_reason": reason,
    }


def call_backend(query, level, state, demo, decision=None):
    if demo:
        return mock_agent_answer(query, level=level, state=state, user_decision=decision)
    if level == 0:
        from level0 import run
        result = run(query)
        return {**result, "usage": {"total_tokens": (result.get("prompt_tokens") or 0)
                                                   + (result.get("completion_tokens") or 0)}}
    if level == 1:
        from level1 import rag_answer
        result = rag_answer(query)
        return {**result, "latency_s": result.get("latency", 0)}
    from agent import agent_answer
    return agent_answer(query, level=level, state=state, user_decision=decision)


def show_result(result):
    st.write(result["answer"])
    if result.get("abstained"):
        st.caption("Abstained")
    if result.get("stop_reason"):
        st.caption(f"Status · {result['stop_reason']}")
    tokens, latency = st.columns(2)
    tokens.metric("Tokens", result.get("usage", {}).get("total_tokens") or 0)
    latency.metric("Latency", f"{result.get('latency_s', 0):.3f} s")
    for source in result.get("citations") or []:
        st.text(str(source))
    if result.get("steps"):
        st.table([
            {"Step": step.get("step"), "Tool": step.get("tool"),
             "Arguments": json.dumps(step.get("arguments", {}), ensure_ascii=False),
             "Tokens": step.get("tokens"), "Duration (s)": step.get("duration_s"),
             "Error": step.get("error")}
            for step in result["steps"]
        ])


def main():
    st.set_page_config(page_title="Cinephile", page_icon="🎬", layout="wide")
    st.title("🎬 Cinephile")
    demo = st.sidebar.checkbox("Demo mode (simulated data)", value=True)
    level = st.sidebar.selectbox("Level", [0, 1, 2, 3], index=2,
                                 format_func=lambda n: f"Level {n} · " + (
                                     "Baseline", "RAG", "Agent", "Agent + reranking")[n])
    if demo:
        st.caption("Simulated data. Try “What is the plot of Inception?” or “Add Inception to my watchlist”.")

    conversations = st.session_state.setdefault("conversations", {})
    chat = conversations.setdefault((demo, level), {"state": {}, "history": [], "pending": None})

    def submit(query, decision=None):
        try:
            result = call_backend(query, level, deepcopy(chat["state"]), demo, decision)
        except Exception:
            st.error("The request failed. Check the dependencies, index and agent integration.")
            return
        chat["state"] = result.get("state", chat["state"])
        chat["pending"] = result.get("pending_action")
        chat["history"].append(("You" if not decision else "Decision", query or decision.title()))
        chat["history"].append(("Cinephile", result))
        st.rerun()

    for role, entry in chat["history"]:
        with st.chat_message("assistant" if role == "Cinephile" else "user"):
            if role == "Cinephile":
                show_result(entry)
            else:
                st.write(entry)

    pending = chat["pending"]
    if pending:
        args = pending.get("arguments", pending)
        st.warning(f"Confirm {args.get('action', 'change')} for "
                   f"{pending.get('title') or args.get('movie_id') or 'the proposed movie'}.")
        confirm, cancel = st.columns(2)
        request_key = pending.get("request_id") or len(chat["history"])
        if confirm.button("✅ Confirm", key=f"confirm-{demo}-{level}-{request_key}"):
            submit("", "confirm")
        if cancel.button("❌ Cancel", key=f"cancel-{demo}-{level}-{request_key}"):
            submit("", "cancel")

    query = st.chat_input("Ask about a movie or series", disabled=bool(pending))
    if query and query.strip():
        submit(query.strip())

    st.sidebar.subheader("Watchlist")
    if demo:
        movies = chat["state"].get("movies", [])
    else:
        try:
            from tools.watchlist import list_watchlist
            result = list_watchlist()
            movies = (result.get("data") or {}).get("movies", [])
            if not result["ok"]:
                st.sidebar.error("Could not read the watchlist.")
        except Exception:
            movies = []
            st.sidebar.error("Could not read the watchlist.")
    if movies:
        for movie in movies:
            st.sidebar.text(f"{movie['title']} · {movie['movie_id']}")
    else:
        st.sidebar.caption("Empty")


if __name__ == "__main__":
    main()
