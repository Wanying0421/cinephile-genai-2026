# Retrieval comparison (k=5; cases: original=20, paraphrased=20)

| Test set | Chunk size (words) | Method | Recall@5 | MRR@5 | Context words / query | Latency (ms) |
|---|---|---|---|---|---|---|
| original | 100 | dense | 1.000 | 1.000 | 499 | 46 |
| original | 100 | hybrid | 1.000 | 1.000 | 500 | 47 |
| original | 200 | dense | 1.000 | 1.000 | 982 | 47 |
| original | 200 | hybrid | 1.000 | 0.975 | 986 | 43 |
| original | 400 | dense | 1.000 | 1.000 | 1921 | 47 |
| original | 400 | hybrid | 1.000 | 1.000 | 1968 | 42 |
| original | 100 | hybrid+rerank | 1.000 | 0.963 | 499 | 493 |
| paraphrased | 100 | dense | 0.900 | 0.875 | 492 | 50 |
| paraphrased | 100 | hybrid | 0.950 | 0.917 | 502 | 53 |
| paraphrased | 200 | dense | 0.900 | 0.808 | 969 | 53 |
| paraphrased | 200 | hybrid | 0.950 | 0.900 | 990 | 50 |
| paraphrased | 400 | dense | 0.900 | 0.875 | 1945 | 65 |
| paraphrased | 400 | hybrid | 0.950 | 0.892 | 1929 | 50 |
| paraphrased | 100 | hybrid+rerank | 1.000 | 1.000 | 504 | 540 |

Context tokens are roughly 1.3 x context words.
