# Status

Updated by whoever changes it. "Tested" means a command showed it.

The project took its name, Pelorant, on 27 December 2026. Records made before then, such as test output, had the name in them updated. Nothing else in them changed.

## Works and tested

- Local stack: Postgres 19.0, Qdrant 1.21.0 and SeaweedFS 4.59 start with generated passwords and refuse logins without them
- Row security holds on a reused database connection (small sqlx test against Postgres 19.0, not yet in the repo)

- Signal maintenance: 20 fictional documents (27 PDFs) and 400 draft questions pass their checks. No person has accepted any question
- HR policy: 20 fictional documents (29 PDFs) and 1,180 draft questions (900 sealed) pass their checks. I read 55 random sealed questions against the policies and found no wrong key. No person has accepted any question, and at least 10 "unanswerable" ones are borderline (listed in `docs/questions-to-review.md`)
- Reranker: the 8-bit ms-marco-MiniLM-L6-v2 on four cores. On the same 100 questions it finds the right passage as often as the full-size one, and 61 passages take 0.55 to 0.65 seconds instead of 2.0 to 2.2 on a busy M4 (`evals/runs/reranker/`). It ranks one question at a time; others wait their turn
- Release report: the first screen, showing seven example reports marked as made-up data. It covers the verdict, every group, changed answers, stages, history with replay, conditions and the full record, down to one question. Tested in Chromium at four widths, in light, dark and high contrast, by keyboard, by automatic accessibility checks and in print. On this Mac the built page shows its main content in 0.14 s and opens a row in under 0.1 s

- Model layer: answers, streaming and embeddings work with OpenAI, and reranking works locally. 44 tests cover the spending limit, crashes and errors against an imitation provider. Paid calls are off by default
- Model trial: results in `docs/models.md`. $0.0094 spent on it, and $0.0647 in all by 26 December 2026

- Metrics: every code-scored metric, the answer-key marker and single-release intervals. Ranking metrics match `ir_measures` on 1,000 random rankings. The marker agrees with a hand marking on 30 real answers, though one of its rules was added after seeing them. Dashboard measurements, a time and cost breakdown per answer, and release comparison are built. Not yet run on real traces
- Isolation: over 10,000 attempts through the public address, between three organisations and between groups, found no leak. That is a result, not a proof. It also covers what a release, a job or a log may name, and outside links in an answer. Six tests need a real model and have not been tried, so what a real model does with hostile documents is unknown (`docs/evidence/isolation.md`)
- Release gate: `pelorant gate` decides from a results file, and `pelorant validate-gate` measures the gate on simulated releases. Results are in `evals/runs/gate-validation/`
- Second gate: an independent version that can recheck any stored decision. The two gave the same record on 3,000 random runs (`PELORANT_GATE_CASES=3000 PELORANT_GATE_SEED=100`)

- Secure data layer: organisations, members, roles, groups, temporary access, config with origins, audit log, sign-in, job queue and encrypted files. Every table is attacked across organisations as six kinds of user, with no leak found

- Gateway core: answers a question end to end with access checks before search, after search, before the first word and at the end, and keeps a full record of each answer. Tested against the real platform sign-in, data key and database, with a stub in place of paid models. Its own time per answer is 0.19 ms (half of answers) and 0.21 ms (95%), measured with stubs and one question at a time. It runs in the local stack
- Question path additions: answer cache, eval requests, request limits, trace export and release swaps under load. At 200 questions a second for a minute, with a stub model, no record was lost (`evals/runs/gateway-load/2026-12-25-80b6bcc.json`, run by the worker, not repeated by the reviewer)
- Uploads, parsing, releases, index builds and deletion. `kill -9` at every stage doubles nothing and embeds nothing twice. A deletion is checked in every place before it counts as done
- Read API: answers, traces, comparing two answers, analytics, overview, reports and models. Checked at 100,000 traces
- App: sign-in, Overview, Ask, Answers, Trace, Compare, Documents, Releases, Reports and Analytics. Every screen but Reports was opened on the real services as an owner, and some as a reviewer and an employee. The rest of the testing is on example data in Chromium
- The whole path with the real services: `scripts/seed_demo.py` uploads the 29 HR files, publishes, asks five questions and prints their traces, all through the app's address. Reading the files took about six minutes. Run with the stub model, so its answers say nothing about quality
- Eval runs: importing questions, running them through the real gateway, scoring, the gate's looks, stopping and continuing, in a worker of their own. One full free run of the 240 HR tuning questions finished in 4 minutes in the local stack, with the stub model. 11 of its 240 answers lost reranking to the 3 second limit while other jobs used this Mac, and were refused
- Several people at once: up to 8 asking together all got an answer on this Mac, with stub answers and the real reranker. The middle wait is 3.6 to 6.4 seconds with 8. With 16, some answers skip reranking and say so (`evals/runs/isolation/load-2026-12-26-e04ffad*.json`)
- A gate that can say yes: the hard checks are measured and not assumed, people accept test questions one at a time on a screen, and gate settings are chosen before a run. A promotion was shown end to end in tests, with stand-in answers. No real release has been promoted by the gate
- Where to refuse: one finished run is replayed at every refusal line. The replay matched real runs on all 240 HR questions, with the stub model. A small real gain over 240 questions reads as clear only about 1 time in 10
- All four hard checks are measured on the running app: the 240 tuning questions with the stand-in model passed them on 26 December 2026
- A report for a run of one release, and a deletion that also removes the test questions and stored test-set copies that quote the document
- Making a release live is refused when its models aren't the ones running, because it would refuse every question
- First answers from the real model: 20 tuning questions, chosen at random across the eight types, on 26 December 2026. 18 right, 1 wrong, 1 unclear, for $0.0041. Too few to call a quality score, and the refusal line isn't tuned yet. The wrong one answered a question the documents don't answer

- First full test of the answers with real models: all 240 HR tuning questions, once, for $0.0505, on 26 December 2026. Right on 121 of 133 it should answer (91.0%), and declined 90 of 107 it should decline (84.1%). No passage the asker may not read in 13,296. By the rules set beforehand this is inconclusive: declining isn't good enough yet. No person has accepted these questions (`docs/evaluations/hr-dev-luna-results.md`)

- `make dev` starts everything and creates the database tables

## Works but untested

- Batch mode in the model layer: tested only against the imitation provider
- Swapping to a local answer model: the same tests pass on both kinds of connection, but no real local model has been run

- Judge-scored gating: unit tests and the two-gate comparison cover it, but no simulation has measured its false promotion rate. Don't let a judge's scores promote anything before that

- Release report: not tried with a real screen reader, a touch device, Firefox or Safari. It reads example files, not a server
- App: promoting a release and uploading a PDF were done through the API on the real services, not by clicking. Not tried in Firefox, Safari or with a screen reader

## Not built

- Answering questions that compare an old version of a document with the new one: search covers only the version in force that day
- Release 4 is live and needs paid calls, which are off. Until they are on, or a stand-in release is live, the demo can't answer new questions

- Metrics: judge scoring, and recall without access filters
- Gate: planted pipeline faults, which need the real pipeline
- Data layer: a sign-in limit shared between server processes
- Gateway: trying a release on live traffic. Its request limits and answer cache are per process, and it has not met a real OpenTelemetry collector
- One test is not steady: `test_right_cited_answers_to_answerable_questions_are_promoted_stubbed` failed once on 26 December 2026, when its run ended early on a busy Mac, and then passed 12 times. The cause isn't known. It now prints the reason a run gives for ending
- The checks of a run don't cover sources shown with a refusal that never had a prompt
- Deletion, three narrow gaps: if the database fails between storing a record's texts and the record, and the document is deleted before the next try, those texts stay in storage with nothing pointing at them; a test question that is being asked at the moment its document is deleted may leave its own wording in one trace, and a run that fails while starting may leave a stored copy of its questions that no deletion finds
- Reports: single runs have no interval for each group, and a hard check doesn't say when its tests last ran
- `docs/build-plan.md` from phase 3 onwards
- The public filings domain
