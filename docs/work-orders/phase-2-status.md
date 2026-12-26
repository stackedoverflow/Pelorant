# Phase 2: where it is

Updated 26 December 2026. Nothing is pushed. What works is in `STATUS.md`; this is what is left.

| Order | Branch | State |
|---|---|---|
| A to G | | Reviewed and merged into `build` |
| H, a gate that can say yes | `work/gate-ready` | Being built |
| I, reports and questions people can use | `work/report-screens` | Being built |
| J, where to refuse | | Merged. Its screen is part of order I |
| K, several people at once, and the faults the attacks found | `work/crowd` | Started |

## Next, in order

1. Review and merge H, I, J and K.
2. Rerun every test suite on `build`.
3. Ask the user before the next paid run, with its highest cost: tune the refusal threshold, then the first full comparison of two releases.
4. A person accepts the test questions (`docs/questions-to-review.md`). No release can be promoted by the gate before that.

## Faults found by the isolation and load tests, being fixed in order K

- **Two people asking at once get almost only refusals** on this Mac, shared with other work: reranking runs past 3 seconds. One at a time gives none (`evals/runs/isolation/load-2026-12-26-c05f7e3.json`).
- A release's detail, its changes and the jobs list tell a reviewer the ID and version of documents they can't open.
- The gateway passes on outside links and images that a model writes. The screens show them as plain text.
- The platform's access log holds search words and version names.
