# Phase 2: where it is

Updated 26 December 2026. Nothing is pushed. What works is in `STATUS.md`; this is what is left.

| Order | Branch | State |
|---|---|---|
| A to G | | Reviewed and merged into `build` |
| H, a gate that can say yes | | Merged |
| I, reports and questions people can use | | Merged |
| J, where to refuse | | Merged |
| K, several people at once, and the faults the attacks found | | Merged |

## Next, in order

1. Done on 26 December 2026: the 240 tuning questions with the real model, for $0.0505 (`docs/evaluations/hr-dev-luna-results.md`). No refusal line helped. Next is the prompt, compared with Release 4. Ask the user before that paid run, with its highest cost.
2. A person accepts the test questions (`docs/questions-to-review.md`, or on the Test sets screen). No release can be promoted by the gate before that.
3. Ask again before the first full comparison of two releases.

## Several people at once

Measured on this Mac with stub answers and the real reranker, which ranks one question at a time (`evals/runs/isolation/load-2026-12-26-e04ffad*.json`).

- With 1, 2, 4 and 8 people asking together, every question was answered. Before, two at once got almost only refusals.
- Waiting is the cost. With 8 asking, the middle answer took 3.6 to 6.4 seconds, before any time a real model needs.
- With 16, the wait reaches its 8-second limit: 9 of 69 answers skipped reranking, or 47 of 65 while a release was being published. Each says so. Once a refusal line is tuned, these become refusals instead.
