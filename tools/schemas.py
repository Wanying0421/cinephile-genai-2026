"""JSON schemas for the model-facing tools, plus their effect classification.

Every tool is classified by effect in TOOL_EFFECTS:
  - "read"  : no side effect, executed directly by the agent loop;
  - "write" : changes shared state, so it only PREPARES a request and the
              agent loop stops until the user confirms in the UI.
The classification is kept outside the schemas because the OpenAI API rejects
unknown keys in function definitions.
"""
from copy import deepcopy


def _nullable(kind, **rules):
    return {"type": [kind, "null"], **rules}


FUNCTION_SCHEMAS = [
    {
        "name": "rag_search",
        "description": "Search the local corpus of movie and TV plot summaries (Wikipedia) and get a grounded answer with [chunk_id] citations. Use it for plots, characters, directors, settings and themes. Returns abstained=true when the corpus does not contain the answer.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 500}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_movies",
        "description": "Search TMDB by a movie title or title keywords. Returns up to five matches from page one. This is not genre discovery. Use year=null when no exact release year is requested.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1, "maxLength": 200},
                "year": {"type": ["integer", "null"], "minimum": 1000, "maximum": 9999},
            },
            "required": ["query", "year"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_movie_details",
        "description": "Get a movie's title, release date, overview, runtime and genres using its TMDB movie ID.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {"movie_id": {"type": "integer", "minimum": 1, "maximum": 2147483647}},
            "required": ["movie_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "discover_movies",
        "description": "Filter TMDB movies by genre, release-year range, minimum rating (0-10) and/or a person (actor or director name). Returns up to ten movies sorted by popularity. Set unused filters to null; give at least one filter. Genres: action, adventure, animation, comedy, crime, documentary, drama, family, fantasy, history, horror, music, mystery, romance, science fiction, thriller, war, western.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "genre": _nullable("string", minLength=1, maxLength=40),
                "year_gte": _nullable("integer", minimum=1000, maximum=9999),
                "year_lte": _nullable("integer", minimum=1000, maximum=9999),
                "min_rating": _nullable("number", minimum=0, maximum=10),
                "person": _nullable("string", minLength=1, maxLength=100),
            },
            "required": ["genre", "year_gte", "year_lte", "min_rating", "person"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_recommendations",
        "description": "Get up to five TMDB recommendations of movies similar to the movie with this TMDB movie ID.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {"movie_id": {"type": "integer", "minimum": 1, "maximum": 2147483647}},
            "required": ["movie_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "recommend_from_watchlist",
        "description": "Recommend up to five movies based on the movies already in the watchlist, excluding those already saved. Read-only.",
        "strict": True,
        "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
    },
    {
        "name": "search_tv",
        "description": "Search TMDB TV series by title or keywords. Returns up to five shows with first air date and a short overview. Use first_air_year=null when no year is requested.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1, "maxLength": 200},
                "first_air_year": _nullable("integer", minimum=1000, maximum=9999),
            },
            "required": ["query", "first_air_year"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_watchlist",
        "description": "Read the current shared watchlist (movie IDs and titles). Read-only.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "update_watchlist",
        "description": "Propose adding or removing a movie in the shared local watchlist. This prepares a pending action, not an executed change. If needs_confirmation is true, show the exact proposal and wait for the user's decision through the application UI. Never claim a pending proposal was executed.",
        "strict": True,
        "parameters": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "remove"]},
                "movie_id": {"type": "integer", "minimum": 1, "maximum": 2147483647},
            },
            "required": ["action", "movie_id"],
            "additionalProperties": False,
        },
    },
]

TOOL_EFFECTS = {
    "rag_search": "read",
    "search_movies": "read",
    "get_movie_details": "read",
    "discover_movies": "read",
    "get_recommendations": "read",
    "search_tv": "read",
    "recommend_from_watchlist": "read",
    "get_watchlist": "read",
    "update_watchlist": "write",
}

assert set(TOOL_EFFECTS) == {f["name"] for f in FUNCTION_SCHEMAS}, "every tool needs an effect"


def get_tool_effect(name):
    """Return "read" or "write"; unknown tools are treated as write (fail safe)."""
    return TOOL_EFFECTS.get(name, "write")


def get_tool_schemas(api="chat_completions"):
    """Return independent tool definitions for the chosen OpenAI API shape."""
    functions = deepcopy(FUNCTION_SCHEMAS)
    if api == "chat_completions":
        return [{"type": "function", "function": item} for item in functions]
    if api == "responses":
        return [{"type": "function", **item} for item in functions]
    raise ValueError("api must be chat_completions or responses")
