# Phase 2: where it is

Updated 26 December 2026. Nothing is pushed. What works is in `STATUS.md`; this is what is left.

| Order | Branch | State |
|---|---|---|
| A to G | | Reviewed and merged into `build` |
| H, a gate that can say yes | `work/gate-ready` | Being built |
| I, reports and questions people can use | `work/report-screens` | Being built |
| J, where to refuse | | Merged. Its screen is part of order I |
| K, several people at once, and the faults the attacks found | | Merged |

## Next, in order

1. Review and merge H and I.
2. Rerun every test suite on `build`.
3. Ask the user before the next paid run, with its highest cost: tune the refusal threshold, then the first full comparison of two releases.
4. A person accepts the test questions (`docs/questions-to-review.md`). No release can be promoted by the gate before that.

## Several people at once

Measured on this Mac with stub answers and the real reranker, which ranks one question at a time (`evals/runs/isolation/load-2026-12-26-e04ffad*.json`).

- With 1, 2, 4 and 8 people asking together, every question was answered. Before, two at once got almost only refusals.
- Waiting is the cost. With 8 asking, the middle answer took 3.6 to 6.4 seconds, before any time a real model needs.
- With 16, the wait reaches its 8-second limit: 9 of 69 answers skipped reranking, or 47 of 65 while a release was being published. Each says so. Once a refusal line is tuned, these become refusals instead.
