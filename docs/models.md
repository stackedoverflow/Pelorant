# Model trial

Run on 25 December 2026 on the HR tuning questions, which no person has accepted yet. This is a small trial to choose defaults, not a quality claim. The release gate makes the real decisions.

## Search

133 questions with evidence, 482 passages, meaning-based search only (keyword search isn't built yet). Raw results: `evals/runs/trial/search-minilm.json` and `search-gte8.json`.

| Setup | Evidence in top 5 | Evidence in top 8 | Rank of first evidence (MRR) | Added time for 20 passages |
|---|---|---|---|---|
| Small embedding, no reranker | 0.945 | 0.959 | 0.901 | none |
| Small + MiniLM reranker | 0.918 | 0.934 | 0.902 | 0.24 s |
| Small + gte reranker (8-bit) | 0.926 | 0.962 | 0.903 | 1.49 s |
| Large embedding, no reranker | 0.939 | 0.956 | 0.917 | none |
| Large + MiniLM reranker | 0.930 | 0.941 | 0.907 | 0.26 s |

- **Embedding: `text-embedding-3-small`.** The large model costs 6.5 times more. Its difference was too small to tell apart from zero on every measure (top 5: -0.6 points, 95% interval -3.1 to +1.9).
- **Reranker: always part of the pipeline, model not settled.** Neither one improved these results, but this test can't say much about reranking in general. MiniLM slightly lowered evidence in the top 8 (-2.5 points, interval -5.3 to -0.1). This is one small, tidy collection where the right passage was usually near the top already. Large, messy or table-heavy collections leave a reranker more to fix. So every domain reranks by default, its own evals choose the model and depth, and each trace shows what reranking moved. We compare models again in phase 2 with keyword search and the maintenance tables.

## Answers

30 questions, `gpt-6-luna`, prompt `prompts/answer.v1.md`, 6 passages. Raw results: `evals/runs/trial/answers-none-30.json`. I marked these by hand, because the code checker isn't built yet.

- **25 of 30 right.** Too few for a firm percentage.
- **3 misses came from search.** The needed passage wasn't in the prompt, and luna declined to guess.
- **2 misses came from luna.** It answered "No" when the documents don't say, where it should have refused.
- **Format:** every answer opened with a short, direct line and a source number, or with the refusal signal.
- **Cost:** $0.000084 per answer on average, for 728 tokens in and 22 out.
- **Time:** 1.0 s median, 0.7 to 1.6 s, whole answer.
- **Reasoning: off.** On 10 questions, "low" gave the same results and used no reasoning tokens (`answers-low-10.json`).

## Spending

$0.0094 in total for this trial, including three connection tests, from the spending record.

## A bug this caught

The first search run scored almost perfectly because my script had dropped most of the text and only kept questions it could still answer. The script now stops if any words are lost. The product needs the same guard: chunking must report text kept, and questions whose evidence is missing must count as failures.
