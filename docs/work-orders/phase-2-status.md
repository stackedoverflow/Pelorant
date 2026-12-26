# Phase 2: where it is

Updated 26 December 2026. Nothing is pushed. What works is in `STATUS.md`; this is what is left.

| Order | Branch | State |
|---|---|---|
| A, B, C, D, E | | Reviewed and merged into `build` |
| F, eval runs | `work/eval-runs` | Built, its worker is finishing the evidence. Not reviewed |
| G, isolation and load | `work/isolation` | Started |

## Next, in order

1. Review and merge F, then G.
2. Rerun every test suite on `build`.
3. Ask the user before the next paid run, with its highest cost: tune the refusal threshold, then the first full comparison of two releases.

## Open points

- When both searches time out, the gateway answers `internal`. `deadline` would be truer (in order G).
- A reviewer who can't open every document may see hidden documents' IDs in a release's detail (in order G, not confirmed).
- Reranking takes 0.7 to 1.7 seconds of a 2 second answer. Try fewer candidates or a faster model through the gate.
