"""Rerank hybrid candidates with a query-passage cross-encoder."""
from functools import lru_cache

MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"
CANDIDATE_COUNT = 20


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(MODEL_NAME)


def rerank_passages(query, passages, k=5):
    """Return the highest-scoring passages, preserving metadata and tie order."""
    if not passages:
        return []

    pairs = [(query, f"{p['title']}\n{p['text']}") for p in passages]
    scores = _model().predict(pairs, show_progress_bar=False)
    ranked = sorted(zip(passages, scores), key=lambda pair: float(pair[1]), reverse=True)
    return [passage for passage, _ in ranked[:k]]
