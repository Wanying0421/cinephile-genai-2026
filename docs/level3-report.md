# Level 3 — Cross-encoder reranking

Level 3 extends the Level 2 agent by adding a reranking step to its RAG pipeline. Hybrid search retrieves 20 candidate passages. The `cross-encoder/ms-marco-MiniLM-L-6-v2` model scores each query–passage pair, and the five highest-ranked passages are passed to the answer generator.

## Retrieval results

| Query set | Recall@5 (hybrid) | Recall@5 (reranked) | MRR@5 (hybrid) | MRR@5 (reranked) | Retrieval latency |
|---|---:|---:|---:|---:|---:|
| Original | 1.000 | 1.000 | 1.000 | 0.963 | 47 → 493 ms |
| Paraphrased | 0.950 | 1.000 | 0.917 | 1.000 | 53 → 540 ms |

Reranking helped on paraphrased queries. A relevant result appeared in the top five for every paraphrased query, and the first relevant result ranked first in every case. On original queries, Recall@5 stayed at 1.000 and MRR@5 decreased slightly. Retrieval latency increased roughly tenfold on both query sets.

## Limitations

The reranker can only reorder the 20 passages returned by hybrid search. If the first stage misses a relevant passage, reranking cannot recover it. These results measure retrieval quality and latency. End-to-end task success for Levels 2 and 3 will be measured with the integrated agent.
