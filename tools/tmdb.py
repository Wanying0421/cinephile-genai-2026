"""TMDB search and details tools for the Cinephile agent."""

import os
from pathlib import Path

import requests
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

BASE_URL = "https://api.themoviedb.org/3"


def _failure(code, message):
    return {
        "ok": False,
        "data": None,
        "error": {"code": code, "message": message},
    }


def _success(data):
    return {"ok": True, "data": data, "error": None}


def _get(path, params=None):
    """Make a read-only request without exposing credentials in errors."""
    token = os.getenv("TMDB_READ_TOKEN", "").strip()
    api_key = os.getenv("TMDB_API_KEY", "").strip()

    if not token and not api_key:
        return _failure(
            "MISSING_CREDENTIALS",
            "Configure TMDB_READ_TOKEN or TMDB_API_KEY in your local .env.",
        )

    headers = {"accept": "application/json"}
    query_params = {"language": "en-US", **(params or {})}

    if token:
        headers["Authorization"] = f"Bearer {token}"
    else:
        query_params["api_key"] = api_key

    try:
        response = requests.get(
            f"{BASE_URL}{path}",
            headers=headers,
            params=query_params,
            timeout=(5, 20),
        )
    except requests.exceptions.Timeout:
        return _failure("TIMEOUT", "The TMDB request timed out.")
    except requests.exceptions.RequestException:
        return _failure("NETWORK_ERROR", "Could not connect to TMDB.")

    if response.status_code == 401:
        return _failure("UNAUTHORIZED", "TMDB rejected the credentials.")
    if response.status_code == 404:
        return _failure("NOT_FOUND", "The requested movie was not found.")
    if response.status_code == 429:
        return _failure("RATE_LIMITED", "TMDB rate limit reached. Retry later.")
    if not response.ok:
        return _failure(
            "API_ERROR",
            f"TMDB returned HTTP {response.status_code}.",
        )

    try:
        payload = response.json()
    except ValueError:
        return _failure("INVALID_RESPONSE", "TMDB returned invalid JSON.")

    if not isinstance(payload, dict):
        return _failure("INVALID_RESPONSE", "Unexpected TMDB response format.")

    return _success(payload)


def search_movies(query, year=None):
    """Return up to five matches from the first TMDB results page."""
    if not isinstance(query, str) or not query.strip():
        return _failure("INVALID_ARGUMENT", "query must be a non-empty string.")

    if year is not None:
        if type(year) is not int or not 1000 <= year <= 9999:
            return _failure(
                "INVALID_ARGUMENT",
                "year must be a four-digit integer.",
            )

    params = {
        "query": query.strip(),
        "include_adult": "false",
        "page": 1,
    }
    if year is not None:
        params["primary_release_year"] = year

    result = _get("/search/movie", params)
    if not result["ok"]:
        return result

    payload = result["data"]
    matches = payload.get("results")
    if not isinstance(matches, list):
        return _failure("INVALID_RESPONSE", "TMDB returned no results list.")

    movies = []
    for movie in matches[:5]:
        if not isinstance(movie, dict) or type(movie.get("id")) is not int:
            return _failure("INVALID_RESPONSE", "Invalid movie in TMDB results.")

        movies.append({
            "movie_id": movie["id"],
            "title": movie.get("title"),
            "release_date": movie.get("release_date"),
            "genre_ids": movie.get("genre_ids", []),
            "source_url": f"https://www.themoviedb.org/movie/{movie['id']}",
        })

    return _success({
        "query": query.strip(),
        "year": year,
        "total_results": payload.get("total_results", 0),
        "movies": movies,
    })


def get_movie_details(movie_id):
    """Return the details of one movie identified by its TMDB ID."""
    if type(movie_id) is not int or not 1 <= movie_id <= 2147483647:
        return _failure(
            "INVALID_ARGUMENT",
            "movie_id must be a positive 32-bit integer.",
        )

    result = _get(f"/movie/{movie_id}")
    if not result["ok"]:
        return result

    movie = result["data"]
    if movie.get("id") != movie_id:
        return _failure("INVALID_RESPONSE", "Unexpected movie identifier.")

    return _success({
        "movie_id": movie["id"],
        "title": movie.get("title"),
        "release_date": movie.get("release_date"),
        "overview": movie.get("overview"),
        "runtime": movie.get("runtime"),
        "genres": movie.get("genres", []),
        "source_url": f"https://www.themoviedb.org/movie/{movie_id}",
    })

# ---------------------------------------------------------------------------
# Filter / recommendation tools (Level 2, read-only)
# ---------------------------------------------------------------------------

GENRES = {
    "action": 28, "adventure": 12, "animation": 16, "comedy": 35, "crime": 80,
    "documentary": 99, "drama": 18, "family": 10751, "fantasy": 14,
    "history": 36, "horror": 27, "music": 10402, "mystery": 9648,
    "romance": 10749, "science fiction": 878, "sci-fi": 878, "scifi": 878,
    "thriller": 53, "war": 10752, "western": 37,
}
GENRE_NAMES = {
    28: "Action", 12: "Adventure", 16: "Animation", 35: "Comedy", 80: "Crime",
    99: "Documentary", 18: "Drama", 10751: "Family", 14: "Fantasy",
    36: "History", 27: "Horror", 10402: "Music", 9648: "Mystery",
    10749: "Romance", 878: "Science Fiction", 53: "Thriller", 10752: "War",
    37: "Western",
}
MIN_VOTES_WITH_RATING = 200  # ignore titles rated by a handful of users


def _valid_year(value):
    return value is None or (type(value) is int and 1000 <= value <= 9999)


def _person_id(name):
    """Resolve an actor/director name to a TMDB person ID (most popular match)."""
    result = _get("/search/person", {"query": name.strip(), "page": 1})
    if not result["ok"]:
        return None, result
    people = result["data"].get("results")
    if not isinstance(people, list) or not people:
        return None, _failure("NOT_FOUND", "No person with this name was found on TMDB.")
    first = people[0]
    if not isinstance(first, dict) or type(first.get("id")) is not int:
        return None, _failure("INVALID_RESPONSE", "Invalid person in TMDB results.")
    return {"person_id": first["id"], "name": first.get("name")}, None


def discover_movies(genre=None, year_gte=None, year_lte=None, min_rating=None, person=None):
    """Filter movies by genre, release-year range, minimum rating and/or a person.

    Returns up to ten movies sorted by popularity. All filters are optional, but
    at least one must be given.
    """
    if all(v is None for v in (genre, year_gte, year_lte, min_rating, person)):
        return _failure("INVALID_ARGUMENT", "Give at least one filter.")
    if not (_valid_year(year_gte) and _valid_year(year_lte)):
        return _failure("INVALID_ARGUMENT", "year_gte and year_lte must be four-digit integers.")
    if year_gte is not None and year_lte is not None and year_gte > year_lte:
        return _failure("INVALID_ARGUMENT", "year_gte must not be greater than year_lte.")
    if min_rating is not None:
        if type(min_rating) not in (int, float) or not 0 <= min_rating <= 10:
            return _failure("INVALID_ARGUMENT", "min_rating must be a number between 0 and 10.")

    params = {"include_adult": "false", "sort_by": "popularity.desc", "page": 1}
    applied = {}
    if genre is not None:
        if not isinstance(genre, str) or genre.strip().lower() not in GENRES:
            allowed = ", ".join(sorted(GENRES))
            return _failure("INVALID_ARGUMENT", f"Unknown genre. Allowed values: {allowed}.")
        params["with_genres"] = GENRES[genre.strip().lower()]
        applied["genre"] = GENRE_NAMES[params["with_genres"]]
    if year_gte is not None:
        params["primary_release_date.gte"] = f"{year_gte}-01-01"
        applied["year_gte"] = year_gte
    if year_lte is not None:
        params["primary_release_date.lte"] = f"{year_lte}-12-31"
        applied["year_lte"] = year_lte
    if min_rating is not None:
        params["vote_average.gte"] = min_rating
        params["vote_count.gte"] = MIN_VOTES_WITH_RATING
        applied["min_rating"] = min_rating
    if person is not None:
        if not isinstance(person, str) or not person.strip():
            return _failure("INVALID_ARGUMENT", "person must be a non-empty string.")
        found, error = _person_id(person)
        if error:
            return error
        params["with_people"] = found["person_id"]
        applied["person"] = found["name"]

    result = _get("/discover/movie", params)
    if not result["ok"]:
        return result
    matches = result["data"].get("results")
    if not isinstance(matches, list):
        return _failure("INVALID_RESPONSE", "TMDB returned no results list.")

    movies = []
    for movie in matches[:10]:
        if not isinstance(movie, dict) or type(movie.get("id")) is not int:
            return _failure("INVALID_RESPONSE", "Invalid movie in TMDB results.")
        movies.append({
            "movie_id": movie["id"],
            "title": movie.get("title"),
            "release_date": movie.get("release_date"),
            "rating": movie.get("vote_average"),
            "genres": [GENRE_NAMES.get(g, str(g)) for g in movie.get("genre_ids", [])],
            "source_url": f"https://www.themoviedb.org/movie/{movie['id']}",
        })
    return _success({
        "filters": applied,
        "total_results": result["data"].get("total_results", 0),
        "movies": movies,
    })


def get_recommendations(movie_id):
    """Return up to five TMDB recommendations for a movie."""
    if type(movie_id) is not int or not 1 <= movie_id <= 2147483647:
        return _failure("INVALID_ARGUMENT", "movie_id must be a positive 32-bit integer.")
    result = _get(f"/movie/{movie_id}/recommendations", {"page": 1})
    if not result["ok"]:
        return result
    matches = result["data"].get("results")
    if not isinstance(matches, list):
        return _failure("INVALID_RESPONSE", "TMDB returned no results list.")
    movies = [{
        "movie_id": m["id"],
        "title": m.get("title"),
        "release_date": m.get("release_date"),
        "source_url": f"https://www.themoviedb.org/movie/{m['id']}",
    } for m in matches[:5] if isinstance(m, dict) and type(m.get("id")) is int]
    return _success({"movie_id": movie_id, "movies": movies})


def search_tv(query, first_air_year=None):
    """Search TMDB TV series by title or keywords (up to five matches)."""
    if not isinstance(query, str) or not query.strip():
        return _failure("INVALID_ARGUMENT", "query must be a non-empty string.")
    if not _valid_year(first_air_year):
        return _failure("INVALID_ARGUMENT", "first_air_year must be a four-digit integer.")
    params = {"query": query.strip(), "include_adult": "false", "page": 1}
    if first_air_year is not None:
        params["first_air_date_year"] = first_air_year
    result = _get("/search/tv", params)
    if not result["ok"]:
        return result
    matches = result["data"].get("results")
    if not isinstance(matches, list):
        return _failure("INVALID_RESPONSE", "TMDB returned no results list.")
    shows = [{
        "tv_id": s["id"],
        "name": s.get("name"),
        "first_air_date": s.get("first_air_date"),
        "overview": (s.get("overview") or "")[:300],
        "source_url": f"https://www.themoviedb.org/tv/{s['id']}",
    } for s in matches[:5] if isinstance(s, dict) and type(s.get("id")) is int]
    return _success({"query": query.strip(), "shows": shows})
