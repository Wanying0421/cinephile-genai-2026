"""Validate model tool calls manually before dispatching to approved functions."""
import json

from . import tmdb, watchlist
from .schemas import FUNCTION_SCHEMAS


def _failure(code, message):
    return {"ok": False, "data": None, "error": {"code": code, "message": message}}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("Non-standard JSON constant")


def _validate(arguments, schema):
    """Validate the flat scalar schemas used here; this is not a general validator."""
    properties = schema["properties"]
    if any(key not in properties for key in arguments):
        return "Unexpected tool arguments are not allowed."
    if any(key not in arguments for key in schema["required"]):
        return "Required tool arguments are missing."
    for key, value in arguments.items():
        rule = properties[key]
        types = rule["type"] if isinstance(rule["type"], list) else [rule["type"]]
        valid = (
            ("null" in types and value is None)
            or ("integer" in types and type(value) is int)
            or ("number" in types and type(value) in (int, float) and value == value and abs(value) != float("inf"))
            or ("string" in types and isinstance(value, str))
        )
        if not valid:
            return f"Invalid argument type for {key}."
        if value is None:
            continue
        if "enum" in rule and value not in rule["enum"]:
            return f"Invalid value for {key}."
        if isinstance(value, str):
            if not value.strip() or not rule.get("minLength", 0) <= len(value) <= rule.get("maxLength", float("inf")):
                return f"Invalid text length or empty value for {key}."
        if type(value) in (int, float):
            if value < rule.get("minimum", -float("inf")) or value > rule.get("maximum", float("inf")):
                return f"Argument {key} is outside its allowed range."
    return None


def _rag_search(query, rerank=False):
    """Level 1 RAG as a tool. rerank=True is the Level 3 extension (Member C)."""
    try:
        from level1 import rag_answer
        rerank_applied = False
        if rerank:
            try:
                result = rag_answer(query, rerank=True)
                rerank_applied = True
            except TypeError:  # rerank parameter not implemented yet
                result = rag_answer(query)
        else:
            result = rag_answer(query)
    except Exception as error:  # missing index, model download, API error...
        return _failure("RAG_ERROR", f"RAG search failed: {type(error).__name__}.")
    return {"ok": True, "error": None, "data": {
        "answer": result.get("answer"),
        "citations": result.get("citations", []),
        "abstained": result.get("abstained", False),
        "abstention_reason": result.get("abstention_reason"),
        "rerank_applied": rerank_applied,
        "usage": result.get("usage", {}),
    }}


def _recommend_from_watchlist(db_path):
    """Merge TMDB recommendations for the 3 most recently saved movies."""
    saved = watchlist.list_watchlist(db_path=db_path)
    if not saved["ok"]:
        return saved
    movies = saved["data"]["movies"]
    if not movies:
        return _failure("EMPTY_WATCHLIST", "The watchlist is empty, add a movie first.")
    known = {m["movie_id"] for m in movies}
    seeds = sorted(movies, key=lambda m: m["added_at"], reverse=True)[:3]
    found, error = {}, None
    for seed in seeds:
        result = tmdb.get_recommendations(seed["movie_id"])
        if not result["ok"]:
            error = result
            continue
        for movie in result["data"]["movies"]:
            if movie["movie_id"] in known:
                continue
            entry = found.setdefault(movie["movie_id"], {**movie, "because_of": []})
            entry["because_of"].append(seed["title"])
    if not found and error:
        return error
    ranked = sorted(found.values(), key=lambda m: len(m["because_of"]), reverse=True)
    return {"ok": True, "error": None, "data": {"movies": ranked[:5]}}


def execute_tool(name, arguments, *, session_id=None, db_path=None, rerank=False):
    """Execute a model-facing tool; session, storage path and rerank are trusted context.

    arguments is a JSON string or decoded dict. Approval and confirmation
    callbacks are deliberately absent from this registry.
    """
    functions = {item["name"]: item for item in FUNCTION_SCHEMAS}
    if not isinstance(name, str) or name not in functions:
        return _failure("UNKNOWN_TOOL", "The requested tool is not available.")
    if isinstance(arguments, str):
        if len(arguments) > 10000:
            return _failure("INVALID_ARGUMENT", "Tool arguments exceed the size limit.")
        try:
            arguments = json.loads(arguments, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        except (ValueError, RecursionError):
            return _failure("INVALID_ARGUMENT", "Tool arguments must be valid JSON with unique keys.")
    if type(arguments) is not dict:
        return _failure("INVALID_ARGUMENT", "Tool arguments must be a JSON object.")
    error = _validate(arguments, functions[name]["parameters"])
    if error:
        return _failure("INVALID_ARGUMENT", error)

    if name == "rag_search":
        return _rag_search(arguments["query"], rerank=rerank)
    if name == "discover_movies":
        return tmdb.discover_movies(**arguments)
    if name == "get_recommendations":
        return tmdb.get_recommendations(arguments["movie_id"])
    if name == "recommend_from_watchlist":
        return _recommend_from_watchlist(db_path)
    if name == "search_tv":
        return tmdb.search_tv(arguments["query"], first_air_year=arguments["first_air_year"])
    if name == "get_watchlist":
        return watchlist.list_watchlist(db_path=db_path)
    if name == "search_movies":
        return tmdb.search_movies(arguments["query"], year=arguments["year"])
    if name == "get_movie_details":
        return tmdb.get_movie_details(arguments["movie_id"])
    if name == "update_watchlist":
        return watchlist.update_watchlist(arguments["action"], arguments["movie_id"], session_id=session_id, db_path=db_path)
    return _failure("UNKNOWN_TOOL", "The requested tool is not available.")
