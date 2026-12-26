# Phase 2: where it is

Updated 26 December 2026. Nothing is pushed. What works is in `STATUS.md`; this is what is left.

| Order | Branch | State |
|---|---|---|
| A, B, C, D, F | | Reviewed and merged into `build` |
| E, the rest of the screens, second pass | `work/web-screens` | Built. Being reviewed |
| G, isolation and load | `work/isolation` | Attacks built. They found faults, listed below. Load tests under way |
| H, a gate that can say yes | `work/gate-ready` | Started |
| J, where to refuse | `work/refusal-line` | Started |
| I, reports and questions people can use | `work/report-screens` | Starts when E is merged |

## Next, in order

1. Review and merge E, then G, H and I.
2. Rerun every test suite on `build`.
3. Ask the user before the next paid run, with its highest cost: tune the refusal threshold, then the first full comparison of two releases.
4. A person accepts the test questions (`docs/questions-to-review.md`). No release can be promoted by the gate before that.

## Faults found by the isolation tests, not fixed yet

- A release's changes and manifest tell a reviewer the ID and version of documents they can't open.
- The gateway passes on outside links and images that a model writes, though `query-events.md` says it doesn't.
- The platform's log quotes document text or names.
- Three tests of guessed IDs between organisations fail. Cause not known yet.
