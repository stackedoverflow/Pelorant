# Retrieval, routing and cache formulas

Test vectors: `golden/fusion.json`, `golden/bucket.json`, `golden/cache-key.json`.

## Fusion

Weighted reciprocal rank, whole numbers only, so every language gets the same order.

- Ranks start at 1. `points = weight_bp * 1_000_000_000 / (k + rank)`, rounded down. A passage missing from a list gets 0 from it.
- `score = dense points + keyword points`. `weight_bp` is 0 to 10,000; `k` is 1 to 1,000.
- Order by score, highest first. Break ties by better dense rank, then better keyword rank (missing is worst), then `chunk_id` ascending as text.
- Dense and keyword lists are themselves ordered by engine score, highest first, then `chunk_id`.

## Reranking

Every release reranks. It is a permanent stage, on by default, and each domain's own evals choose the model, how many passages go in and how many come out. A release may set the reranker to `none` only as a recorded choice, compared through the gate like any other change. Its refusal check then follows `degraded_policy`, but the trace is not marked degraded.

The rerank stage's `out_count` is the number of passages kept for packing. The trace keeps every passage's fused rank, reranker score and reranked rank, so anyone can see what reranking moved into the prompt and what it pushed out.

**How many go in.** `reranker.candidates` (built in: 30, from 5 to 200) passages, the best by fused rank, are sent to the reranker. The rest keep fused order behind the scored ones, get no score, and can't be kept while a scored passage is left. A manifest without the field sends all of them, up to 200. Why 30: replaying 240 stored answers, 30 instead of about 57 lost evidence in 3 of 165 questions even with meaning search replaced by random numbers, and halved the text to rank.

**Waiting beats refusing.** The stage may take 8 seconds, waiting for a turn included, and never past the request's deadline. The model layer keeps the queue (`model-layer.md`), so a request that has given up is never ranked. The stage's settings record `waited_ms` and `candidates`.

Order by reranker score, highest first, then fused rank. If the reranker fails or times out, keep fused order and mark the trace `degraded`.

## What the retrieval metrics score

`retrieval.*` scores the fused list, before reranking. The `rerank.*` metrics compare that order with the final one, so each stage gets its own credit or blame.

## Packing

Take passages in order. Skip one that would pass the token budget and try the next. Skip a passage whose spans are fully inside one already packed. Record every skip as `over_budget` or `duplicate`.

## Refusal check

`score` is the best reranker score among packed passages, in millionths. Answer when `score >= threshold`; otherwise refuse and show the nearest sources the user may read. Without a reranker, or in degraded mode, there is no reranker score: use the release's `degraded_policy`, `answer` or `refuse`. Its built-in value follows the threshold: `answer` while none is tuned, because the score decides nothing then, and `refuse` once one is. With nothing packed, always refuse.

## Canary bucket

`bucket` = the first 8 bytes of SHA-256(`<experiment_id>:<session_id>`) as an unsigned big-endian number, modulo 10,000. The session goes to the candidate when `bucket < share_bp`. Store the result at the session's first request, and read the stored value after that.

## Cache key

SHA-256 of the canonical JSON of `{org_id, domain_id, release_id, access_hash, tombstone_version, as_of, question}`. `question` is NFC, trimmed, with each run of whitespace (Unicode `White_Space`) as one space; case is kept. `access_hash` is the SHA-256 of the canonical JSON of the sorted, unique group IDs in force.

Never cache degraded, incomplete or errored answers. Follow-up questions in a session aren't cached, nor are refusals or requests that name a release.

The key alone isn't enough: changing a document's groups raises no version number. So a hit is used only if the asker can read exactly the same documents, through the same groups, as when the answer was stored, and every passage it read is loaded again under row security for the asker.
