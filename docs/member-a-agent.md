# Level 2 agent: interface for Members B and C

## Call it
```python
from agent import agent_answer

out = agent_answer("Find sci-fi movies after 2010 and add the first one to my watchlist",
                   level=2,            # 0, 1, 2 or 3 (3 = rag_search with rerank=True)
                   test_id=3)          # optional, written to the trace
if out["needs_confirmation"]:          # a write tool was proposed, nothing written yet
    out = agent_answer("", level=2, state=out["state"], user_decision="confirm")   # or "cancel"
```
Optional keyword arguments: `session_id`, `db_path` (use a temporary SQLite file in eval),
`trace_dir`, `resume_after_confirm` (default True: after a confirmation the loop continues
so multi-step tasks can finish).

## Result (Interface 1)
| key | meaning |
|---|---|
| `answer` | final text (or the confirmation question) |
| `citations` | chunk IDs returned by `rag_search` |
| `abstained` | answer starts with "I don't know" |
| `needs_confirmation`, `pending_action` | `{tool_name, arguments, request_id, action, movie_id, title}` |
| `state` | pass it back unchanged with `user_decision` |
| `steps` | list of `{step, type: llm/tool/confirmation/rag, tool, arguments, effect, ok, error, tokens, duration_s, result}` |
| `usage` | tokens **cumulative over the whole task** (agent calls + RAG calls) |
| `latency_s` / `latency_total_s` | this call / whole task without user think time |
| `stop_reason` | `completed`, `pending_confirmation`, `cancelled`, `max_steps`, `max_tokens`, `error` |

## Tools (`tools/schemas.py`)
| tool | effect |
|---|---|
| rag_search, search_movies, get_movie_details, discover_movies, get_recommendations, search_tv, get_watchlist | read |
| update_watchlist | **write**: only prepares a request; applied by `confirm_watchlist_action` after `user_decision="confirm"` |

Effects live in `TOOL_EFFECTS`; unknown tools are treated as write. Limits: `AGENT_MAX_STEPS=6`
LLM calls and `AGENT_MAX_TOKENS=16000` tokens per task (override in `.env`).

## Traces
One JSON line per call in `traces/level{N}.jsonl` (`trace_logger.read_runs(level)` loads them).
A confirmed task produces two lines with the same `run_id`.

## For B (eval)
* multi-step final state: `from tools.watchlist import list_watchlist; list_watchlist(db_path=...)`
* use a fresh `db_path` per test case so runs do not influence each other.

## For C (Level 3)
`tools/registry.py` calls `rag_answer(query, rerank=True)` when `level=3`; until the parameter
exists it falls back to `rag_answer(query)` and reports `rerank_applied: false` in the trace.
