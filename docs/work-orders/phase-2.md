# Phase 2 work orders

One path that works end to end: sign in, upload a document, publish a release, ask a question, open the trace and see exactly why the answer came out as it did. The plan is `docs/build-plan.md`; this page says who builds what.

## Rules for every order

- Read `CLAUDE.md`, your sections of `SPEC.md`, and every contract named in your order before writing code.
- Edit only the paths you own. If a contract looks wrong, stop and report it. Don't work around it.
- Look up current documentation for every library call you aren't sure of. Pinned versions are in `docs/stack.md`.
- Tests use real Postgres, Qdrant and SeaweedFS. Only the model layer may be the stub, and those test names say so. Tests make their own organisations and clean up after themselves, because the stack is shared with other workers.
- No paid calls. Never set `PELORANT_PAID_CALLS`, never read `.env`, never touch `.spend/`. The local reranker is free to use.
- Never type a measured number into code, a screen or a document. It comes from a recorded run, or it reads "Not measured".
- Prove your tests can fail: break the code in at least eight places that matter, one at a time, and record which test caught each. Restore the code each time.
- Run test files side by side (`-n 4`) where they are independent. Prefix release builds and browser runs with `scripts/heavy`.
- Aim for at most 3,000 new lines. Prefer less code. No unused options, no layers with one user.
- Finish with `make evidence PKG=<name>`, commit to your branch, and report: what works, what doesn't, what you didn't test, and every contract question. Never push. Don't start other agents.

## A. Ingestion, releases and deletion (`work/ingest`)

**Owns** `platform/src/pelorant_platform/{ingest,parse,releases,store}/`, `platform/Dockerfile`, the `platform` and `worker` services in `compose.yaml`, their tests, `docs/evidence/ingest.md`. May add its router and command to `core/app.py` and `core/cli.py`, one line each.

**Read** SPEC 3, 4.1 to 4.3 and 6; `releases.md`, `scope.md`, `positions.md`, `canonical-json.md`, `model-layer.md`, `schema.sql`; Documents, Jobs and Releases in `api.d.ts`.

**Build**
1. Every endpoint under Documents, Jobs and Releases in `api.d.ts`.
2. `pelorant-platform work`: a worker that claims parse, index and purge jobs.
3. Parsing with Docling, and the plain-text parser beside it for comparison. Run it in a separate process with a time and a memory limit, no network, and models fetched ahead of time. Hidden text, empty pages, scanned pages and low agreement become `problems` a person can act on.
4. Chunking that keeps headings and table headers as `context`, never cuts inside a table row, and proves no text was lost.
5. Embedding in batches through the model layer, with stored vectors. Then Qdrant, with the text sent to its built-in BM25 the same way `gateway/` sends questions. Read `gateway/src/store/` so both sides match.
6. Manifests, promotion, rolling back, and deletion with its check.
7. A lint rule, with a test, that Qdrant can only be used inside `store/`, and that every call there takes a scope.

**Done when** a worker killed with `kill -9` at each stage finishes on restart with no duplicate and no second embedding call; a deleted document with a unique marker is found nowhere in a database dump, Qdrant, stored files (decrypted) or logs; and a document uploaded through the API is answered from by the real gateway with the stub model layer.

## B. Session, answers, traces, analytics and runs (`work/read-api`)

**Owns** `platform/src/pelorant_platform/reads/`, `platform/src/pelorant_platform/core/`, their tests, `docs/evidence/read-api.md`.

**Read** SPEC 4.6, 4.7, 4.10 and 6; `trace.schema.json`, `why-codes.json`, `records.schema.json`, `permissions.json`, `scope.md`; Session, Overview, Answers and traces, Analytics, Runs and reports, Models in `api.d.ts`.

**Build**
1. Every endpoint in those sections. Session cookies exactly as described there, with tests for a request from another site and for a stolen cookie.
2. The numbers come from `evals/src/pelorant_evals/metrics/`. Don't compute any statistic twice. If something is missing there, report it.
3. `why` sentences filled by code from `why-codes.json`. An unknown code shows its code, never an empty line.
4. Trace comparison that names the first place two answers went different ways: release, access, search, reranking, packing, refusal check, answer.
5. A check that the running API returns exactly the shapes in `api.d.ts`. Generate or compare types from the OpenAPI file, and make the check fail on a planted difference.
6. Access: someone who can't read one passage's document can't read the trace. Every endpoint is attacked across tenants and across groups.

**Done when** all of that passes on traces written by the real gateway, and a page of answers and one day of analytics are timed on 100,000 stored traces, with the numbers recorded.

## C. Finish the query path (`work/gateway-2`)

**Owns** `gateway/`, its evidence file `docs/evidence/gateway-query-path.md`.

**Read** SPEC 4.3 to 4.5, 4.8 to 4.10; `query-events.md` (eval requests and `cached` are new), `retrieval.md`, `releases.md`, `scope.md`, `trace.schema.json`.

**Build**
1. Eval requests, as `query-events.md` says. Test that `as_groups` can only narrow access.
2. The answer cache: in memory, bounded in bytes and time. A hit still checks access and tombstones, writes its own trace with `cached_from`, and costs nothing. Raising `tombstone_version` or promoting a release makes old entries unreachable.
3. Telemetry through OpenTelemetry with OpenInference names: IDs, timings, counts, scores and costs, and never any text. Off unless an address is set. A slow or missing collector must never slow an answer.
4. A limit on requests per person and per organisation, with 429 and `Retry-After`.
5. Release swaps while questions run: each answer uses one release from start to end.
6. Load at a fixed request rate against the stub model layer, saved as a run file. Report Pelorant's own time apart from the time spent waiting for others.

**Done when** a swap under load drops nothing and mixes nothing, access removed in the middle of an answer ends in `access_removed`, and each degraded path has a test.

## D. The app, asking, and the trace (`work/web-app`)

**Owns** `web/`, the `web` service in `compose.yaml` (Caddy 2.11.9: the built site, `/api` to the platform, `/v1` to the gateway without buffering), `docs/evidence/web-app.md`.

**Read** SPEC 5 in full, 4.10; `docs/design.md`; `api.d.ts`, `query-events.md`, `why-codes.json`, `answer-format.md`.

**Build**
1. **The frame.** Sign-in, organisation and domain switcher, the rail, breadcrumbs that name real things, ⌘K over real objects. Screens that don't exist yet aren't in the rail. Load each screen's code only when it is opened.
2. **Reports list** at `/d/<domain>/reports`: each run is one row with its verdict, the main reason in words, and the change with its interval drawn on one shared scale. The report opens from it and leads back to it. The seven example reports stay reachable for development, marked as example data, and never mix with real ones.
3. **Ask.** The answer streams in. Sources sit beside it, and hovering or focusing a claim marks its passage. Refusals show the nearest passages and say why. Every state in `query-events.md` has its own designed form. "Why this answer" opens the trace.
4. **The trace.** The deepest screen, and the one this product is judged on. It opens with the sentence: what happened and why. Below it:
   - the answer, each claim tied to its passage and its checks
   - the passages' journey: one line per passage from meaning search and keyword search, through fusion and reranking, into the prompt and the citation. You see at once what reranking moved, what was dropped, and at which step
   - the refusal check: each passage's score on one axis, with the threshold as the zero line
   - time: every stage on one axis, parallel stages overlapping, waiting for others told apart from our own time, unexplained time shown as such
   - every decision with its inputs, what was used (release, models, prompt, settings), cost per call, the exact prompt, and the raw record
   - selecting a passage marks it everywhere at once: journey, scores, prompt and answer
   - incomplete and degraded traces say what is missing. A purged text says so
5. **Compare two traces** side by side, opening on the first difference.

**Style** follows the finished report exactly: same tokens, same grid, same plot marks. Build with recorded example responses that follow `api.d.ts`, kept in `web/fixtures/api/`, used only by tests and the development server.

**Done when** the steps in `docs/design.md` "Before calling a screen done" pass for each screen at 1440, 1920, 1024 and 390, in light, dark and high contrast; keyboard only; no script file over 500 kB; no accessibility violations.

## Second wave

### E. The rest of the screens (`work/web-screens`)

**Owns** `web/`, `docs/evidence/web-screens.md`, `scripts/evidence.d/web-screens`. **Read** SPEC 5, `docs/design.md`, `releases.md`, `eval-runs.md`, `api.d.ts`, `words.json`.

1. **Overview** at `/`: one row per domain, opening with what needs doing, most urgent first. A quiet domain looks quiet.
2. **Documents.** A list with state, problems and who may read it. Upload by dropping files or choosing them, with groups required before anything is sent, and progress by stage that is still right after a reload. One document: the original page beside its parsed text. Pointing at a paragraph marks its box on the page, and the other way round. Chunks can be drawn over both, with lost text and problems marked where they are. Deleting says what it can't reach, then shows what was removed and checked.
3. **Releases.** The draft against live, as differences a person can read. Publishing, then the build's progress. Promoting shows which of the three cases applies, and without the gate it asks for a reason. Rolling back. A history of what was live and when, on one time axis.
4. **Answers.** Every filter in `api.d.ts`, kept in the address. The filters read as one sentence. A row leads to its trace, and two chosen rows lead to Compare.
5. **Analytics.** One question at a time ("How long do answers take?"), drawn over time with release changes marked, its spread beside it, and the answers behind any point one step away. No grid of cards, no single numbers without a sample size.
6. **Test sets and new runs.** Import with every problem listed, then start a run after seeing its size and highest cost.

### F. Eval runs (`work/eval-runs`)

**Owns** `evals/src/pelorant_evals/run/`, `platform/src/pelorant_platform/runs/`, `evals/src/pelorant_evals/cli.py`, their tests, `docs/evidence/eval-runs.md`, `scripts/evidence.d/eval-runs`. One line each in `core/app.py` and the worker's list of job kinds.

**Read** SPEC 4.6 and 4.7, `eval-runs.md`, `gate.md`, `records.schema.json`, `fixtures.md`, `answer-format.md`, `query-events.md`; the finished `metrics/`, `gate/`.

Build everything in `eval-runs.md` and its endpoints, and `pelorant eval`, `pelorant compare` and `pelorant gate` for the command line. `evals/` stays a library that doesn't know the platform: it takes something that asks and something that stores. The report it writes must open on the finished report screen without changes. Judges come later, as their own order.

**Done when** a run on the HR tuning set, with the stub model layer and the real gateway, survives `kill -9` without asking anything twice, its report matches a report worked out separately from the stored results, and stopping at the right look is proved against the reference gate.

### G. Isolation and load tests (`work/isolation`)

**Owns** `tests/isolation/`, `tests/load/`. Every attack in SPEC 4.9 for every ordered pair of organisations, through the public addresses only.
  - Include: a reviewer compares two traces whose releases differ by a document they can't open. The reply must be 200 and must not name it.

## Third wave

### H. A gate that can say yes (`work/gate-ready`)

**Owns** `platform/src/pelorant_platform/runs/`, `evals/src/pelorant_evals/run/`, one new migration, `core/cli.py`, `scripts/code-version`, the build arguments in `compose.yaml`, `Makefile` and the Dockerfiles, their tests, `docs/evidence/gate-ready.md`, `scripts/evidence.d/gate-ready`.

**Read** `eval-runs.md` (Accepting questions, Settings of the gate, Hard checks), `gate.md`, `permissions.json`, `schema.sql`, `api.d.ts`.

1. Reading, accepting and retiring test questions.
2. The four hard checks, `safety_checks`, `scripts/code-version` and `pelorant-platform record-safety`.
3. Gate settings on a run, and in its estimate.
4. A run whose job fails for good ends as `incomplete`. `pelorant continue` on the command line.

**Done when**, with the stub model layer and the real gateway: a comparison with a really better release ends in `promote` and goes live by that decision; the same comparison with one planted leak, one deleted passage, one invented source, one unaccepted question, a cost over budget or no stored isolation result never does, each for its own stated reason. Plant the faults in stored traces or in the database, not in the code that checks them. No test may accept questions through a path a person couldn't use.

### I. Reports and questions people can use (`work/report-screens`)

**Owns** `web/`, `docs/evidence/report-screens.md`, `scripts/evidence.d/report-screens`. Starts when E is merged.

1. **A report for a run of one release.** Today it is shown as a comparison with half of it missing. It has no verdict, no "new release" and no change column. It answers, in this order: how good are this release's answers; where do they go wrong, and at which stage; which questions failed, each opening its trace; how fast and at what cost; how this was measured. In the reports list such a run is a row of its own kind, with its share of right answers and its interval, never "Release ? against 3".
2. **Accepting questions.** One question at a time, made for doing 900 of them: the question and expected answer on one side, the evidence marked in its document on the other. Accept, retire with a reason, skip and go back all work from the keyboard. It shows how far along the set is, and what that still blocks.
3. **Starting a run** shows the gate's settings, says in words what each one means, and marks the ones changed from the built-in value.
4. **Hard checks** say what was tried, how often, and when. `not_run` says what to do about it.
5. Faults seen in the live report: long IDs overlap the next column; measures have raw names ("Retrieval ndcg at 10", "Refusal wrong refusal"), which `words.json` must replace; "every run below is example data" is untrue for runs with the stand-in model, which are real runs whose answers mean nothing. Say that.
6. Faults that real data showed after order E:
   - Test questions asked by a run appear under the owner's "Recent answers" on Ask, and in every figure on Analytics (295 answers, of which 268 were a run's). Both must default to people's own questions. Analytics may offer "test questions" as a choice, and says which it shows.
   - Overview says "4.2% right" from a run with the stand-in model. Show no score from such a run there; say that no real model has been tested yet.
   - In a trace, seven passages from one document carry the same title. Add what tells them apart, its heading or page, in the journey, the evidence list and the table.
   - "3+" above a bar on Overview isn't clear. "Recent answers" on Ask sits higher than the title beside it. Two lines touch above "Is it right?".
   - A member who types the address of Analytics gets an error with "Try again", which can't help. Say who may see it and lead back.

### J. Where should it refuse? (`work/refusal-line`)

**Owns** `evals/src/pelorant_evals/metrics/refusal_line.py`, one read module and its route in `platform/src/pelorant_platform/reads/`, their tests, `docs/evidence/refusal-line.md`, `scripts/evidence.d/refusal-line`.

**Read** `eval-runs.md` "Choosing the refusal line", `retrieval.md` "Refusal check", `api.d.ts` `RefusalLine`, `metrics/`.

The sums live in `evals/` and know nothing of the platform. The endpoint only gathers stored results and traces.

**Done when** the counts match a slow recount done separately for every line on random runs; replaying with a line gives the same counts as a real stub run of a release that has that line; and on simulated runs where no line helps, `clear` is true in at most 5% of them, measured and written down.

The screen is part of order I: the scores of questions that should be answered and of those that should be refused, on one axis, with a line to drag. The four counts change as it moves, and any point opens its trace.

### K. Several people at once, and the faults the attacks found (`work/crowd`)

**Owns** `gateway/`, `models/`, `config/`, the `rerank` service in `compose.yaml`, `platform/src/pelorant_platform/releases/` and the jobs list, the access log's settings, `tests/isolation/`, `tests/load/`, their tests, `docs/evidence/crowd.md`, `scripts/evidence.d/crowd`.

Order G showed that two people asking at once is enough to turn nearly every answer into a refusal: reranking runs past its 3 seconds, and the server keeps ranking for requests that have given up. Reranking itself is not up for discussion.

1. `retrieval.md` "How many go in" and "Waiting beats refusing"; `model-layer.md` `at_once`; the built-in `degraded_policy`.
2. No outside links or images (`query-events.md`). Test every split of a link across streamed pieces.
3. Hidden documents never named in releases, changes and jobs (`releases.md`).
4. The access log keeps method, path without IDs' names or any query, status and time. No search words, titles or version names.
5. The expected failures in `tests/isolation/` become ordinary tests. Add: what a reviewer who can't open a document sees of an eval run's questions and results.
6. Its result file says `code_version` as `eval-runs.md` describes, once order H has `scripts/code-version`.

**Done when** 1, 2, 4 and 8 people asking at once with the real reranker get no refusal caused by waiting, or the report says plainly at how many it begins and what limits it; and the full isolation suite passes with no expected failure except those that need a real model.
