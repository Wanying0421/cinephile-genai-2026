"""Cinephile GenAI - Streamlit UI for Levels 0, 1 and 2.

Run:  streamlit run app.py

- Level 0: LLM alone (level0.run)
- Level 1: RAG with citations (level1.rag_answer)
- Level 2: tool-using agent (agent.agent_answer) with confirm/cancel controls
  bound to the exact pending request_id.

Every interaction is appended to results/ui_traces.jsonl.
"""
import json
from base64 import b64encode
from pathlib import Path
import os
import secrets
from copy import deepcopy
from inspect import signature
import sys
from datetime import datetime, timezone

import streamlit as st
from dotenv import load_dotenv

load_dotenv()
sys.path.append(os.path.abspath(os.path.dirname(__file__)))


def _try_import(name):
    try:
        return __import__(name), None
    except Exception as e:  # show the reason in the UI instead of crashing
        return None, f"{type(e).__name__}: {e}"


level0, level0_err = _try_import("level0")
level1, level1_err = _try_import("level1")
agent, agent_err = _try_import("agent")
try:
    from tools.watchlist import list_watchlist
except Exception:
    list_watchlist = None

TRACE_FILE = os.path.join("results", "ui_traces.jsonl")
LEVELS = {
    "Level 0 · LLM alone": 0,
    "Level 1 · RAG": 1,
    "Level 2 · Agent (tools)": 2,
    "Level 3 · Agent + reranking": 3,
}

st.set_page_config(page_title="Cinephile GenAI", page_icon="🎬", layout="wide")

@st.cache_data
def projector_image():
    path = Path(__file__).with_name("assets") / "cinephile-projector.jpg"
    return b64encode(path.read_bytes()).decode("ascii") if path.is_file() else ""


def render_banner():
    image = projector_image()
    background = (
        f", url(data:image/jpeg;base64,{image}) center right / cover" if image else ""
    )
    st.markdown(
        f"""
<style>
.cinephile-banner {{
    background: linear-gradient(90deg, #101827 0%, #101827dd 38%, #10182718 100%){background};
    border: 1px solid #354259;
    border-radius: 1rem;
    padding: clamp(1.5rem, 5vw, 4rem);
    margin-bottom: 1.25rem;
}}
.cinephile-banner h1 {{
    font-family: Georgia, serif;
    font-size: clamp(2.5rem, 5.5vw, 4.8rem);
    line-height: 1.05;
    padding: 0;
    color: #F6F1E7;
}}
.cinephile-banner p {{
    margin: .65rem 0 0;
    color: #F6F1E7;
    font-size: 1.15rem;
}}
</style>
<header class="cinephile-banner">
    <h1>Cinéphile</h1>
    <p>Your film &amp; TV assistant</p>
</header>
""",
        unsafe_allow_html=True,
    )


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

def show_result(result):
    st.write(result["answer"])
    if result.get("abstained"):
        st.caption("Abstained")
    if result.get("stop_reason"):
        st.caption(f"Status · {result['stop_reason']}")
    tokens, latency = st.columns(2)
    tokens.metric("Tokens", result.get("usage", {}).get("total_tokens") or 0)
    latency.metric("Latency", f"{result.get('latency_s', 0):.3f} s")
    if sources := result.get("citations"):
        with st.expander(f"Sources ({len(sources)})"):
            for source in sources:
                st.text(str(source))
    if result.get("steps"):
        with st.expander(f"Tool activity · {len(result['steps'])} calls"):
            st.table([
                {"Step": step.get("step"), "Tool": step.get("tool"),
                 "Arguments": json.dumps(step.get("arguments", {}), ensure_ascii=False),
                 "Tokens": step.get("tokens"), "Duration (s)": step.get("duration_s"),
                 "Error": step.get("error")}
                for step in result["steps"]
            ])

def main():
    render_banner()
    demo = True
    level = st.sidebar.selectbox("Level", [0, 1, 2, 3], index=2,
                                 format_func=lambda n: f"Level {n} · " + (
                                     "Baseline", "RAG", "Agent", "Agent + reranking")[n])
    if demo:
        st.caption("Simulated data. Try “What is the plot of Inception?” or “Add Inception to my watchlist”.")

    conversations = st.session_state.setdefault("conversations", {})
    chat = conversations.setdefault((demo, level), {"state": {}, "history": [], "pending": None})

    def submit(query, decision=None):
        try:
            result = mock_agent_answer(query, level=level, state=chat["state"], user_decision=decision)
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
        if confirm.button("✅ Confirm", key=f"confirm-{demo}-{level}-{request_key}", type="primary"):
            submit("", "confirm")
        if cancel.button("❌ Cancel", key=f"cancel-{demo}-{level}-{request_key}"):
            submit("", "cancel")

    query = st.chat_input("Ask about a movie or series", disabled=bool(pending))
    if query and query.strip():
        submit(query.strip())

    st.sidebar.subheader("Watchlist")
    movies = chat["state"].get("movies", [])
    if movies:
        for movie in movies:
            with st.sidebar.container(border=True):
                st.text(f"{movie['title']} · {movie['movie_id']}")
    else:
        st.sidebar.caption("Empty")

st.sidebar.header("🎬 Cinéphile")
if st.sidebar.toggle("Demo mode (simulated data)", value=False):
    main()
    st.stop()


ss = st.session_state
ss.setdefault("session_id", secrets.token_urlsafe(24))  # unpredictable, per conversation
ss.setdefault("agent_state", {})
ss.setdefault("history", [])


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def log_trace(entry):
    os.makedirs(os.path.dirname(TRACE_FILE), exist_ok=True)
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(),
             "session_id": ss.session_id, **entry}
    with open(TRACE_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


def current_pending():
    return (ss.agent_state or {}).get("pending_action")


def sources_from_agent_trace(trace):
    """Collect RAG citations and TMDB URLs from the agent's tool results."""
    found = []
    for step in trace or []:
        res = step.get("tool_result")
        if not isinstance(res, dict):
            continue
        for c in res.get("citations") or []:  # rag_search result
            found.append(c)
        data = res.get("data") if isinstance(res.get("data"), dict) else {}
        if data.get("source_url"):
            found.append({"title": data.get("title"), "url": data["source_url"]})
        for m in (data.get("movies") or [])[:5]:
            if isinstance(m, dict) and m.get("source_url"):
                found.append({"title": m.get("title"), "url": m["source_url"]})
    unique, seen = [], set()
    for s in found:
        key = json.dumps(s, sort_keys=True, default=str)
        if key not in seen:
            seen.add(key)
            unique.append(s)
    return unique


def run_agent(query, level, decision=None):
    kwargs = {"state": ss.agent_state, "user_decision": decision}
    if "level" in signature(agent.agent_answer).parameters:
        return agent.agent_answer(query, level=level, **kwargs)
    if level == 3:
        raise RuntimeError("Level 3 requires the Week 4 agent interface.")
    agent.SESSION_ID = ss.session_id
    return agent.agent_answer(query, **kwargs)


def run_query(level, query):
    """Run one user query at the chosen level; return a normalized turn."""
    turn = {"level": level, "query": query, "answer": "", "sources": [], "trace": [],
            "tokens": 0, "latency": 0.0, "stop_reason": None, "pending_action": None,
            "error": None}
    try:
        if level == 0:
            if not level0:
                raise RuntimeError(f"level0 could not be loaded: {level0_err}")
            res = level0.run(query)
            turn.update(answer=res.get("answer", ""),
                        tokens=res.get("prompt_tokens", 0) + res.get("completion_tokens", 0),
                        latency=res.get("latency_s", 0.0),
                        stop_reason="abstained" if res.get("abstained") else "completed")
        elif level == 1:
            if not level1:
                raise RuntimeError(f"level1 could not be loaded: {level1_err}")
            res = level1.rag_answer(query)
            turn.update(answer=res.get("answer", ""), sources=res.get("citations", []),
                        tokens=res.get("usage", {}).get("total_tokens", 0),
                        latency=res.get("latency_s", res.get("latency", 0.0)),
                        stop_reason="abstained" if res.get("abstained") else "completed")
        else:
            if not agent:
                raise RuntimeError(f"agent could not be loaded: {agent_err}")
            note = None
            if current_pending():
                # A new request replaces the old proposal: cancel it first so it
                # can never be confirmed later. Storage stays unchanged.
                old = current_pending()
                cancelled = run_agent("", ss.get("pending_level", 2), "cancel")
                ss.agent_state = cancelled.get("state") or {}
                note = f'Previous pending action on "{old.get("title")}" was discarded.'
            res = run_agent(query, level)
            if res.get("pending_action"):
                ss.pending_level = level
            ss.agent_state = res.get("state") or {}
            turn.update(answer=res.get("answer", ""), trace=res.get("steps", res.get("trace", [])),
                        sources=res.get("citations") or sources_from_agent_trace(res.get("trace")),
                        tokens=res.get("usage", {}).get("total_tokens", 0),
                        latency=res.get("latency_s", res.get("latency", 0.0)),
                        stop_reason=res.get("stop_reason"),
                        pending_action=res.get("pending_action"))
            if note:
                turn["note"] = note
    except Exception as e:
        turn["error"] = f"{type(e).__name__}: {e}"
        turn["answer"] = f"Error: {turn['error']}"
    log_trace({"type": "query", **turn})
    return turn


def apply_decision(request_id, decision):
    """Confirm or cancel. Only acts if request_id is still the current pending one."""
    pending = current_pending()
    if not pending or pending.get("request_id") != request_id:
        ss.history.append({"level": 2, "query": None, "decision": decision,
                           "answer": "This confirmation is no longer valid (the action "
                                     "changed or was already resolved). Nothing was done.",
                           "trace": [], "sources": [], "tokens": 0, "latency": 0.0,
                           "stop_reason": "stale_confirmation", "error": None})
        return
    level = ss.get("pending_level", 2)
    res = run_agent("", level, decision)
    ss.agent_state = res.get("state") or {}
    turn = {"level": level, "query": None, "decision": decision,
            "answer": res.get("answer", ""), "trace": res.get("steps", res.get("trace", [])),
            "sources": [], "tokens": 0, "latency": res.get("latency_s", res.get("latency", 0.0)),
            "stop_reason": res.get("stop_reason"), "error": None,
            "request_id": request_id}
    ss.history.append(turn)
    log_trace({"type": "confirmation", **turn})


def summarize_result(res):
    if not isinstance(res, dict):
        return str(res)[:200]
    if res.get("ok") is False:
        err = res.get("error") or {}
        return f"error `{err.get('code', '')}`: {err.get('message', err)}"
    if "answer" in res and "citations" in res:  # rag_search
        return f"RAG answer with {len(res.get('citations') or [])} citation(s)"
    data = res.get("data") if isinstance(res.get("data"), dict) else {}
    if "movies" in data:
        titles = [f"{m.get('title')} ({(m.get('release_date') or '')[:4]})"
                  for m in data["movies"][:5] if isinstance(m, dict)]
        return f"{len(data['movies'])} movie(s): " + ", ".join(titles)
    if data.get("status"):
        return f"status `{data['status']}`" + (f" — {data.get('title')}" if data.get("title") else "")
    if data.get("title"):
        return f"details for {data['title']}"
    return json.dumps(res, default=str)[:200]


def render_tool_activity(trace):
    if not trace:
        st.caption("No tool calls.")
        return
    if any("tool" in step for step in trace):
        st.table([
            {"Step": step.get("step"), "Tool": step.get("tool"),
             "Arguments": json.dumps(step.get("arguments", {}), ensure_ascii=False),
             "Tokens": step.get("tokens"), "Duration (s)": step.get("duration_s"),
             "Error": step.get("error")}
            for step in trace
        ])
        return
    for step in trace:
        it = step.get("iteration", "")
        if "tool_call" in step:
            st.markdown(f"🔧 **step {it} · `{step['tool_call']}`** "
                        f"`{json.dumps(step.get('arguments', {}), ensure_ascii=False)}`")
        elif "tool_result" in step:
            res = step["tool_result"]
            icon = "⚠️" if isinstance(res, dict) and res.get("ok") is False else "↳"
            st.markdown(f"&nbsp;&nbsp;&nbsp;{icon} {summarize_result(res)}")
        elif "error" in step:
            st.markdown(f"⛔ **step {it} rejected before execution:** {step['error']}")
        elif "confirmation" in step:
            icon = "✅" if step["confirmation"] == "confirm" else "❌"
            st.markdown(f"{icon} user decision **{step['confirmation']}** → "
                        f"{summarize_result(step.get('result'))}")


def render_sources(sources):
    if not sources:
        st.caption("No sources.")
        return
    for s in sources:
        if isinstance(s, dict):
            label = s.get("title") or s.get("doc_id") or s.get("id") or "source"
            url = s.get("url") or s.get("source_url")
            st.markdown(f"- [{label}]({url})" if url else f"- {label}")
        else:
            st.markdown(f"- {s}")


def render_turn(turn, is_last):
    if turn.get("query") is not None:
        with st.chat_message("user"):
            st.write(turn["query"])
            st.caption(f"Level {turn['level']}")
    with st.chat_message("assistant"):
        if turn.get("note"):
            st.info(turn["note"])
        if turn.get("decision"):
            st.caption(f"User clicked **{turn['decision']}**")
        if turn.get("error"):
            st.error(turn["answer"])
        else:
            st.write(turn["answer"] or "_No answer._")

        c1, c2, c3 = st.columns(3)
        c1.metric("Tokens", turn.get("tokens", 0))
        c2.metric("Latency", f"{turn.get('latency', 0.0):.2f} s")
        c3.metric("Stop reason", turn.get("stop_reason") or "—")

        if turn["level"] >= 1 and turn.get("query") is not None:
            with st.expander(f"📚 Sources ({len(turn.get('sources') or [])})"):
                render_sources(turn.get("sources"))
        if turn["level"] >= 2:
            with st.expander("🔧 Tool activity", expanded=is_last):
                render_tool_activity(turn.get("trace"))
            with st.expander("🧾 Raw trace (JSON)"):
                st.json(turn.get("trace") or [])

        # Confirmation controls: only for the newest turn, and only if its
        # request_id is still the one waiting in the agent state.
        pa = turn.get("pending_action")
        cur = current_pending()
        if is_last and pa and cur and cur.get("request_id") == pa.get("request_id"):
            args = pa.get("arguments") or pa
            st.warning(f"**Confirmation required:** {args.get('action', '?').upper()} "
                       f"**{pa.get('title')}** (TMDB id {args.get('movie_id')}) "
                       f"{'to' if args.get('action') == 'add' else 'from'} the watchlist.")
            rid = pa["request_id"]
            b1, b2, _ = st.columns([1, 1, 4])
            if b1.button("✅ Confirm", key=f"confirm_{rid}", type="primary"):
                apply_decision(rid, "confirm")
                st.rerun()
            if b2.button("❌ Cancel", key=f"cancel_{rid}"):
                apply_decision(rid, "cancel")
                st.rerun()


# ----------------------------------------------------------------------------
# Sidebar
# ----------------------------------------------------------------------------
with st.sidebar:
    level_label = st.radio("Level", list(LEVELS.keys()), index=2)
    level = LEVELS[level_label]
    model = getattr(agent, "MODEL", None) or os.getenv("LLM_MODEL", "?")
    st.caption(f"Model: `{model}`")
    for name, err in (("level0", level0_err), ("level1", level1_err), ("agent", agent_err)):
        if err:
            st.error(f"{name} not loaded: {err}")

    st.divider()
    st.subheader("📋 Watchlist")
    if list_watchlist:
        try:
            wl = list_watchlist()
            movies = (wl.get("data") or {}).get("movies", []) if wl.get("ok") else []
            if movies:
                for m in movies:
                    with st.container(border=True):
                        st.text(f"{m['title']} · {m['movie_id']}")
            else:
                st.caption("Empty." if wl.get("ok") else f"Error: {wl.get('error')}")
        except Exception as e:
            st.caption(f"Could not read watchlist: {e}")
    else:
        st.caption("Watchlist module not available.")
    if st.button("🔄 Refresh"):
        st.rerun()

    st.divider()
    if st.button("🗑️ New conversation"):
        if current_pending() and agent:
            run_agent("", ss.get("pending_level", 2), "cancel")
        ss.history = []
        ss.agent_state = {}
        ss.session_id = secrets.token_urlsafe(24)
        st.rerun()
    st.caption(f"Traces saved to `{TRACE_FILE}`")


# ----------------------------------------------------------------------------
# Main area
# ----------------------------------------------------------------------------
render_banner()

for i, turn in enumerate(ss.history):
    render_turn(turn, is_last=(i == len(ss.history) - 1))

prompt = st.chat_input("Ask about a movie or series, or manage your watchlist…")
if prompt:
    with st.spinner(f"Running Level {level}…"):
        ss.history.append(run_query(level, prompt))
    st.rerun()
