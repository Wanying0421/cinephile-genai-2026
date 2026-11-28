# Cinephile demo storyboard

Record after the Week 4 merge. Check the live agent, index and credentials in advance. Start with Inception absent from the demonstration watchlist so the confirmation is visible.

| Time | Show | Narration cue |
|---|---|---|
| 0:00–0:25 | Level 3: “What is the plot of Inception?” Show the answer and its corpus citation. | Level 3 reranks candidate passages before answering from the corpus. |
| 0:25–0:45 | Level 3: “Who composed the music for Inception?” Rehearse that this returns abstention with the final corpus, or use a verified out-of-corpus case. | The assistant abstains when its passages do not support an answer. |
| 0:45–1:15 | Level 2: “Find Inception (2010) and tell me its runtime and genres.” Show the search and details steps, with arguments and timing. | The trace shows how the agent used TMDB to answer. |
| 1:15–1:50 | Ask “Add Inception (2010) to my watchlist.” Show the pending proposal and watchlist, click Confirm, and show the added film. | The application waits for explicit approval before writing to SQLite. |
| 1:50–2:00 | Show the reranking comparison for original and paraphrased questions. | Reranking improved the paraphrased retrieval results and added about half a second per query on our test machine. |
