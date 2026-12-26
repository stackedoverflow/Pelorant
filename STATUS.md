# Status

Updated by whoever changes it. "Tested" means a command showed it.

## Works and tested

- Local stack: Postgres 19.0, Qdrant 1.21.0 and SeaweedFS 4.59 start with generated passwords and refuse logins without them
- Row security holds on a reused database connection (small sqlx test against Postgres 19.0, not yet in the repo)

- Signal maintenance: 20 fictional documents (27 PDFs) and 400 draft questions pass their checks. No person has accepted any question
- HR policy: 20 fictional documents (29 PDFs) and 1,180 draft questions (900 sealed) pass their checks. I read 55 random sealed questions against the policies and found no wrong key. No person has accepted any question, and at least 10 "unanswerable" ones are borderline (listed in `docs/questions-to-review.md`)
- Reranker: the 8-bit ms-marco-MiniLM-L6-v2 on four cores. On the same 100 questions it finds the right passage as often as the full-size one, and 61 passages take 0.55 to 0.65 seconds instead of 2.0 to 2.2 on a busy M4 (`evals/runs/reranker/`). With four questions at once it still takes 2.1 to 2.5 seconds, close to its 3 second limit, so this Mac serves only a few people at a time
- Release report: the first screen, showing seven example reports marked as made-up data. It covers the verdict, every group, changed answers, stages, history with replay, conditions and the full record, down to one question. Tested in Chromium at four widths, in light, dark and high contrast, by keyboard, by automatic accessibility checks and in print. On this Mac the built page shows its main content in 0.14 s and opens a row in under 0.1 s

- Model layer: answers, streaming and embeddings work with OpenAI, and reranking works locally. 44 tests cover the spending limit, crashes and errors against an imitation provider. Paid calls are off by default
- Model trial: results in `docs/models.md`. $0.0094 spent on it, and $0.0142 in all by 26 December 2026

- Metrics: every code-scored metric, the answer-key marker and single-release intervals. Ranking metrics match `ir_measures` on 1,000 random rankings. The marker agrees with a hand marking on 30 real answers, though one of its rules was added after seeing them. Dashboard measurements, a time and cost breakdown per answer, and release comparison are built. Not yet run on real traces
- Isolation: 10,293 attempts through the public address, between three organisations and between groups, found no leak between them. That is a result, not a proof. Inside one organisation it found a release naming hidden documents, a log with search words, and links passed on (order K). What a real model does with hostile documents is not tested (`docs/evidence/isolation.md`)
- Release gate: `assay gate` decides from a results file, and `assay validate-gate` measures the gate on simulated releases. Results are in `evals/runs/gate-validation/`
- Second gate: an independent version that can recheck any stored decision. The two gave the same record on 3,000 random runs (`ASSAY_GATE_CASES=3000 ASSAY_GATE_SEED=100`)

- Secure data layer: organisations, members, roles, groups, temporary access, config with origins, audit log, sign-in, job queue and encrypted files. Every table is attacked across organisations as six kinds of user, with no leak found

- Gateway core: answers a question end to end with access checks before search, after search, before the first word and at the end, and keeps a full record of each answer. Tested against the real platform sign-in, data key and database, with a stub in place of paid models. Its own time per answer is 0.19 ms (half of answers) and 0.21 ms (95%), measured with stubs and one question at a time. It runs in the local stack
- Question path additions: answer cache, eval requests, request limits, trace export and release swaps under load. At 200 questions a second for a minute, with a stub model, no record was lost (`evals/runs/gateway-load/2026-12-25-80b6bcc.json`, run by the worker, not repeated by the reviewer)
- Uploads, parsing, releases, index builds and deletion. `kill -9` at every stage doubles nothing and embeds nothing twice. A deletion is checked in every place before it counts as done
- Read API: answers, traces, comparing two answers, analytics, overview, reports and models. Checked at 100,000 traces
- App: sign-in, Overview, Ask, Answers, Trace, Compare, Documents, Releases, Reports and Analytics. Every screen but Reports was opened on the real services as an owner, and some as a reviewer and an employee. The rest of the testing is on example data in Chromium
- The whole path with the real services: `scripts/seed_demo.py` uploads the 29 HR files, publishes, asks five questions and prints their traces, all through the app's address. Reading the files took about six minutes. Run with the stub model, so its answers say nothing about quality
- Eval runs: importing questions, running them through the real gateway, scoring, the gate's looks, stopping and continuing, in a worker of their own. One full free run of the 240 HR tuning questions finished in 4 minutes in the local stack, with the stub model. 11 of its 240 answers lost reranking to the 3 second limit while other jobs used this Mac, and were refused
- Making a release live is refused when its models aren't the ones running, because it would refuse every question
- First answers from the real model: 20 tuning questions, chosen at random across the eight types, on 26 December 2026. 18 right, 1 wrong, 1 unclear, for $0.0041. Too few to call a quality score, and the refusal line isn't tuned yet. The wrong one answered a question the documents don't answer

- `make dev` starts everything and creates the database tables

## Works but untested

- Batch mode in the model layer: tested only against the imitation provider
- Swapping to a local answer model: the same tests pass on both kinds of connection, but no real local model has been run

- Judge-scored gating: unit tests and the two-gate comparison cover it, but no simulation has measured its false promotion rate. Don't let a judge's scores promote anything before that

- Release report: not tried with a real screen reader, a touch device, Firefox or Safari. It reads example files, not a server
- App: promoting a release and uploading a PDF were done through the API on the real services, not by clicking. Not tried in Firefox, Safari or with a screen reader

## Not built

- Metrics: judge scoring, and recall without access filters
- Gate: planted pipeline faults, which need the real pipeline
- Data layer: a sign-in limit shared between server processes
- Gateway: trying a release on live traffic. Its request limits and answer cache are per process, and it has not met a real OpenTelemetry collector
- **Several people at once:** with two or more asking on a busy M4, over 85% of answers were refused because reranking ran out of time. Being fixed (order K)
- **No comparison can end in promote yet.** The hard checks never run, and nobody can accept test questions on a screen. Both are being built (orders H and I)
- A report for a run of one release: it is shown as a comparison with half missing (order I)
- Eval runs: a job that fails for good leaves its run as "running" (order H)
- `docs/build-plan.md` from phase 3 onwards
- The public filings domain
