# Pelorant

Read `SPEC.md` first. It wins over every other file. `contracts/` defines what the parts agree on, and `docs/build-plan.md` the order of work.

## Rules that always apply

1. Never invent a number. Every metric comes from a recorded run. Missing results read "Not measured".
2. The caller never chooses the tenant. Access comes from the verified token, on the server.
3. "Inconclusive" is a real result. Never round it up to a pass.
4. Local by default. Models may be hosted, but only through `models/`. No provider name, SDK or key anywhere else.
5. Check, don't recall. Read current docs before using a library. Pin exact versions from `docs/stack.md`.
6. Reuse mature engines. Do not write a vector database, tokenizer or model server.
7. Finish vertically. No fake buttons, no TODO screens.
8. Say what is unfinished in `STATUS.md`.
9. Every answer must be explainable from its stored record (SPEC 4.10). Code that makes a decision records the decision, its inputs and its reason.

## Money

- The whole project has $0.90. Never set `PELORANT_PAID_CALLS`, never read `.env`, never call a provider. Use the stub connection.
- Never delete or edit `.spend/`.

## Working here

- Edit only the paths your work order names. Never edit `contracts/`, `SPEC.md` or `PROMPTS.md`. If one looks wrong, stop and report it.
- Tests use real Postgres, Qdrant and SeaweedFS. Only the model layer may be stubbed.
- Report failed and skipped checks. Never weaken a test to make it pass.
- Commit to your own branch. Never push.
- One heavy job at a time (release build, browser run): prefix it with `scripts/heavy`.

## Commands

`make dev` start everything, `make test`, `make lint`, `make demo`, `make eval`, `make reset` (keeps `.spend/`), `make stack-check`, `make evidence PKG=<name>`.

## Style

- Rust: no `unwrap` or `expect` outside tests. Python 3.14 with full types. TypeScript strict.
- Comments explain why, not what. Names use the words in `SPEC.md`.
- Interface text: sentence case, plain words, no hype. Errors say what happened and what to do next.
