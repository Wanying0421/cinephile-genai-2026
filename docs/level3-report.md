# Level 3: cross-encoder reranking

Level 3 retrieves 20 candidates with BM25/FAISS hybrid retrieval and scores each question–passage pair with `cross-encoder/ms-marco-MiniLM-L-6-v2`. The five highest-scoring passages are sent to the same grounded generation pipeline as Level 2. This changes the ranking of corpus passages; TMDB tools and watchlist confirmation still follow the agent workflow.

## Retrieval comparison

Measured on the same evaluation run with 100-word chunks and the NumPy exact-search fallback.

| Query set | Recall@5, hybrid → reranked | MRR@5, hybrid → reranked | Mean retrieval time, ms |
|---|---:|---:|---:|
| Original | 1.000 → 1.000 | 1.000 → 0.963 | 47 → 493 |
| Paraphrased | 0.950 → 1.000 | 0.917 → 1.000 | 53 → 540 |

The largest gain was on paraphrases, where all queries placed a relevant document first in this run. On original queries, recall held while reciprocal rank declined. Reranking added 446–487 ms per query on this machine. The reranker can only reorder the initial candidates, and the metrics credit any passage from a relevant document. End-to-end Level 2 versus Level 3 results belong in the merged evaluation table once it is available.
