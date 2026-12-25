# Phase 2: where it stopped

Stopped on 26 December 2026 at a usage limit. Nothing is pushed, and no paid call was made in phase 2.

**Merged into `build`:** B (read API, reviewed) and D (the app: sign-in, Reports list, Ask, Trace, Compare; reviewed, tested only on example data).

**Finished but not reviewed or merged:** C, on `work/gateway-2`. Its worker reports all checks passing. Before merging, review the answer cache and `as_groups`, and rerun the tests with `--test-threads=4`.

**Stopped before reporting:** A (`work/ingest`, close to done, its evidence run was cut off), E (`work/web-screens`, just started), F (`work/eval-runs`, just started). Uncommitted files are still in their worktrees.

## Next, in order

1. Review and merge C, then A.
2. Add an `eval` budget to `config/models.toml`, set `ASSAY_EVAL_BUDGET` in `compose.yaml`, and add Rust `opentelemetry_sdk` 0.33.1 to `docs/stack.md`.
3. Rebuild the stack with the platform, worker, web and new gateway. Upload the HR documents, publish, ask and open the trace, with the stub model layer.
4. Resume E and F, then G.
5. Ask the user before the first paid run, with its highest cost.

## Known faults and open points

- With real traces, two access checks with the same result share a React key on the Trace screen (found by E).
- `retrieval.md` should say that a cache hit also compares which documents the asker can read.
- Eval traffic meets the limit of 120 questions a minute per person: the runner must honour `Retry-After`.
- When both searches time out, the gateway answers `internal`. `deadline` would be truer.
