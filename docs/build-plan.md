# Pelorant build plan: Sonnet 5.6 builds, Opus 5.6 reviews

The first half is for you. The second half is the work orders the swarm follows. `SPEC.md` stays the contract, so this plan only covers what the spec leaves open or gets wrong.

I first write the shared contracts, `docs/statistics.md`, `docs/design.md` and the reference tests. Sonnet workers then build in parallel, each in its own git worktree. I rerun and review every package before it merges. Prompts 1 to 4 name Fable; here Sonnet writes that code, and I do the hard reasoning up front in those documents.

## What I need from you

1. **Spec changes.** Approve or reject the list in the next section. I'll edit the approved ones into `SPEC.md`, so workers see one contract.
2. **Name: done.** Pelorant, chosen on 27 December 2026. It was free on GitHub, crates.io, PyPI and npm that day. The official trademark registers have not been searched.
3. **Repo licence.** Done: Apache-2.0, chosen on 27 December 2026.
4. **Company filings.** sec.gov asks automated clients to send a contact name and email. Tell me what to send, or download the filings yourself. I won't send your email address unless you tell me to.
5. **Accepting test questions.** The demo's release decisions need about 900 questions accepted by a person, which agents can't do. With 600, a true 10 point gain read "Inconclusive" in 16% of simulated runs instead of 1%.
6. **Judge (optional).** The spec wants the judge from a different model family than the answer model, so luna can't judge luna. When you want judge scores, add a second provider's key or a local model. A judge also needs at least 150 random human labels per domain and metric. The demo doesn't depend on either.
7. **OpenAI key: done.** It is in the git-ignored `.env`, and it can see luna and both embedding models. The account has $1, so the whole build must fit in that. Please check that automatic top-up is off in your OpenAI billing settings.
8. **Your Mac.** I'd install only Rust, and start OrbStack. Python comes through `uv`, and Node 24 is already here. I estimate a peak of about 25 GB of disk. Commits stay local and nothing is pushed.

## Changes and gaps I found

1. **Judge scores can't guard the gate as written (4.5, 4.7).** In my simulation, a judge that was 6 points too kind to the candidate promoted a release with no real gain in 81% of runs by 1,000 questions. Past calibration can't catch this.
   - Fix: people label a random 20% of that run's own question pairs, and the gate tests the corrected difference. That cut it to 0.2%.
   - Metrics checked by code need no labels, so the demo gates on those. Real user traffic has no answer keys, so a live canary always needs labels.
2. **A canary has no matched questions (4.7, 4.8).** Each session sees only one release. Fix: every sampled canary question also runs on the other release in shadow.
3. **Raising the canary share would switch conversations midway (3).** Fix: a session keeps the release it started on. After a rollback it moves to live at its next question and leaves the comparison.
4. **Root-cause replay can't blame the refusal check (4.4).** That is the likeliest fault in the demo story. Fix: add "Refusal check: too strict, or too loose".
5. **The "4 of 5 pass" rule fits retrieval faults only (4.4).** If the right passages were already in the prompt, passing clears the generator instead of blaming it. Fix: generation is confirmed when at most 1 of 5 pass with only the correct passages.
6. **Latency is too noisy for a plain pass or fail check (4.7).** Fix: test the share of requests over budget with the same statistics as the other alarms.
7. **Rule 4 changes: hosted models are allowed (1).** You chose OpenAI for answers and embeddings. Everything else stays local and open source, and a fully local setup must still work.
   - Document text and questions now go to OpenAI. Its docs say API data isn't used for training by default, and abuse logs are kept for up to 30 days. Our deletion job can't reach those logs, so `SECURITY.md` says so.
   - Each organisation can see which provider receives its text, and can restrict itself to local models.
8. **Luna has no dated version to pin (2).** OpenAI lists only `gpt-6-luna`, so the model could change under the same name and the release ID wouldn't show it.
   - Fix: every comparison runs live and candidate side by side in the same run, and never reuses old live answers. A small fixed question set runs before each comparison and raises an alert if answers shift.
9. **Three screens have no prompt:** Isolation, Evals and Settings. I've added them.
10. **Two colour problems (5.2).** Gold on `sunken` is 2.87:1 in light mode, below the 3:1 minimum, so rows with evidence marks never use `sunken`. `third` is hard to tell from blue or gold for some colour-blind people, so it also gets a dashed line.
11. **Two organisations can't hide in an average (4.3).** Each could subtract its own numbers. Fix: suppress cross-organisation figures below five opted-in organisations. The demo will show the suppressed state.
12. **EnterpriseRAG-Bench stays "Not measured" (6).** It accepts an OpenAI key, but its 500,000 documents don't fit a $1 budget.
13. **Local and GPU model servers become optional (3).** They stay available as settings. The GPU one ships marked untested.

## What to expect

- **Small gains will often read "Inconclusive", correctly.** Median questions needed in my simulation: for a 10 point change, about 100 to 280; 5 points, 320 to 1,060; 2 points, 2,400 to 6,600; 1 point, 10,600 to 17,700.
- **The $1 budget shapes the evals.** I estimate $0.0002 per answer (1,500 tokens in, 120 out, no reasoning). Running everything once would cost about $3, so the next section cuts it to about $0.70.
- **Your time is now the slowest part,** mainly accepting the 900 questions.
- **The demo may not follow the script.** We publish whatever happens.

## Spending plan: $1 in total

These are my estimates. Phase 0 checks the real cost per answer on the first 10 questions before anything larger runs.

- **Model trial:** $0.02.
- **Embeddings, including both search benchmarks:** $0.10. Each text is paid for once and then reused.
- **The demo's two release comparisons:** up to $0.38, at OpenAI's half-price batch rate. Batches can take hours. The gate allows stopping as soon as a result is clear, which should save about half.
- **Planted faults:** $0.06. Faults in search are scored without calling luna. Only faults that affect the answer use it, on 100 questions each.
- **Root-cause replay:** $0.05.
- **Other domains, question drafting and live checks:** $0.09.
- **Left over:** about $0.30, for mistakes and reruns.

How the limit is enforced:

- **Hard stop at $0.90, for the whole project, not per day.** The model layer reserves the most a call could cost before sending it, and refuses the call if that would pass the limit. If it can't read its spending record, it refuses everything.
- **Each phase has its own share.** Going over it needs your approval.
- **Everyday tests are free.** They use a stub. Workers can't make paid calls; I run those myself.
- **Every answer has a length limit, and reasoning is off** except for 10 trial questions.
- **Not run on this budget:** answer scores in the transfer matrix (it uses search scores), paid canary traffic (it replays recorded answers, labelled as such), and the daily check for luna changing (I run it only before a comparison).

## What we're using

`docs/stack.md` lists every direct component with its version, release date, licence and last activity. I checked each one live on 25 December 2026.

- **Gateway:** Rust 1.101.0 with axum, tokio and sqlx.
- **Platform and evals:** Python 3.14.11 with FastAPI, SQLAlchemy, Docling, NumPy and SciPy.
- **Web:** React 19.3.1, TypeScript 7.1.2, Vite 8.4.6, React Aria Components and TanStack, on Node 24.
- **Storage:** Postgres 19.0, Qdrant 1.21.0 and SeaweedFS 4.59.
- **Answers:** OpenAI `gpt-6-luna`, at $0.10 per million tokens in and $0.50 out.
- **Embeddings:** OpenAI `text-embedding-3-small`, at $0.02 per million tokens. The large version costs 6.5 times more for a small gain in OpenAI's own scores (64.6% against 62.3%). Phase 0 compares both on our documents.
- **Reranking:** one small open model in Docker, because OpenAI's docs list no reranking service.
- **Archived:** none. MinIO is archived, so we use SeaweedFS.
- **Not the newest, on purpose:** Python (3.15 is out, Docling blocks it), Node 24 instead of 26, and one code generator's private copy of TypeScript.

## How the parts stay swappable

**One model layer.** A small service, `models/`, is the only code that knows any provider exists. The gateway, ingestion and evals ask it for a job, never for a vendor.

- **Jobs:** write an answer, judge, embed, rerank, draft test questions. Each job points to a connection, set in config.
- **A connection** is a provider, a web address, a model name, the name of its key, and what it supports: streaming, fixed output formats, temperature, vector size, limits, price and model family.
- **Adapters:** one covers OpenAI and anything that copies its API, which includes llama.cpp, vLLM and many hosted providers. One covers the reranker. Other providers are one new file each.
- **Keys** live only in this service's environment. They never reach the database, logs, traces, releases or the browser.
- **It also owns** retries, rate limits, time limits, the spending cap and the cost record for each call.

**What a switch costs:**

- **New key, same model:** change the setting. Nothing else moves.
- **New answer model:** a new release, which must pass the gate like any other change.
- **New embedding model:** a new release and a rebuilt index, because vectors from different models can't be compared. The new index builds beside the old one, then swaps in at once.

**Other boundaries.** The vector store, file storage, document parser and model layer each sit behind one small interface that we own. Lint fails if a vendor library is used outside its own folder.

**Vector store: Qdrant, running locally.**

- **Qdrant:** it runs entirely on this Mac and does vector and keyword search in one place. In my test it kept each tenant's keyword statistics separate.
- **Postgres with pgvector:** one service fewer, and its row security would cover vectors too. But the keyword search add-on I checked (pg_textsearch) says its statistics include rows hidden by row security, which breaks the spec's isolation rule. It is the fallback if keyword search ever moves elsewhere.
- **LanceDB:** light, but a published comparison lists no tenant feature.
- **Milvus and Weaviate:** capable, but I found no advantage at our size that justifies changing the spec's choice.

## Order of work

- **Phase 0:** setup, contracts, fictional documents. I stop and show you the model choices and measured speed.
- **Phase 1:** metrics, gate, data layer, gateway and release report, in parallel. I stop and show you the report and the gate's false promotion rate.
- **Phase 2:** one real path from uploaded document to cited answer, with isolation tests.
- **Phase 3:** root-cause replay, canary, main screens.
- **Phase 4:** review, onboarding, live evals, cross-domain.
- **Phase 5:** fresh workers try to break it.
- **Phase 6:** benchmarks, demo, public repo. I stop before anything becomes public.

---

# Work orders

## Rules in every brief

Workers start with no memory of this conversation. Each brief contains these rules, the package text below, and the spec sections and contracts it names.

- Read `CLAUDE.md`, the named spec sections and the named contracts before writing code. Look up current docs for every library.
- Edit only the paths your package owns. If a contract looks wrong, stop and report it. Only I change contracts.
- Tests use real Postgres, Qdrant and SeaweedFS. Only the model layer may be stubbed, and the test name says so. Tests never spend money unless they are named as live tests.
- Never type a measured number into code, docs or UI. Numbers come from run files. Fixture data is marked as such in the file and on screen.
- Report every failed or skipped check.
- Stay under about 3,000 new lines. Past that, stop at a working point, commit, and report what is left.
- Finish with `make evidence PKG=<name>`, which runs the package's checks and saves their real output. Update `STATUS.md`, commit to your branch, never push.

## Machine limits (16 GB of memory)

- At most four workers at once, and only one of them on Rust, to save disk.
- One heavy job at a time (Rust release build or browser run), through a lock shared by all worktrees.
- Workers never see the OpenAI key and never make paid calls. They use the stub.
- Long model runs are resumable and stop cleanly at the spending cap.
- All workers share one running stack, each with its own test database and collection prefix. Pause when free disk drops below 15 GB.

## Contracts I write in phase 0

Each has golden test files that Rust, Python and TypeScript must all reproduce.

- **Release ID:** SHA-256 of canonical JSON (RFC 8785). No decimals anywhere: weights and thresholds are whole numbers, because languages print decimals differently. There are three IDs: index, config (everything except the documents) and release. "Release 13" is a display number and is not hashed.
- **Text positions:** counted in Unicode code points of normalised text, per document version and parser. Rust counts bytes and JavaScript counts UTF-16 units, so both must convert.
- **Scope:** the token carries user, organisation and session. Roles, groups and grants load from Postgres on the server, so removals apply at once. Another tenant's object returns the same 404 as one that doesn't exist.
- **Model layer:** requests, streamed events, errors, usage and cost for each job, plus the connection settings. Releases record provider, model and settings, but never the key or connection name.
- **Qdrant:** payloads hold IDs and access groups, never text. Every search filters on organisation, domain, index, access groups and deletions. Keyword statistics are scoped to organisation, domain and index.
- **Trace:** every stage's inputs, outputs, ranks, scores, cut reasons and seeds, enough to replay a failure later.
- **Query events:** order, error codes, and the "degraded", "incomplete" and "access removed" states.
- **Fusion and canary bucketing:** exact formulas, including tie-breaks.
- **Metrics list:** range, direction, denominator, and whether code or a judge scores it.
- **Answer keys:** typed (number with unit, date, ID, choice, list, refusal) so code can check them.
- **Records:** gate config, gate decision, eval run, diagnosis and human label.
- **API and permissions:** OpenAPI files, and one role table that generates the permission tests.

## Phase 0: Setup (prompt 0)

**0.1 Foundation (me)**
- Commit `SPEC.md` and `PROMPTS.md` as given, then your approved changes. Work on a `build` branch.
- Pin the versions in `docs/stack.md`. Add `make stack-check`, which fails if a pinned component is archived, withdrawn or deprecated, and lists newer releases.
- Use Biome instead of ESLint, because ESLint's TypeScript plugin rejects TypeScript 7. Keep `openapi-typescript` in its own folder with TypeScript 5.9.3.
- Smoke-test Postgres 19.0 with sqlx first, because sqlx's own tests stop at 17. Fall back to 18.7 if it fails.
- Pin the exact Docling version. With an old macOS target, the resolver silently picked Docling 2.9.0.
- Use `make` as the task runner, so a clean clone needs only Docker and make. macOS ships make 3.81, so avoid newer syntax.
- Bind every port to 127.0.0.1. Generate passwords on first run. Close SeaweedFS's admin page, which has no login by default. The reranker has separate ARM and Intel images, so pick by machine.
- On 10 questions, measure luna's real cost with reasoning off, then low. If it matches the estimate, run 30 questions with reasoning off, and compare both embedding models on the HR documents. Record quality, speed and real cost.
  - Always send the reasoning setting. Luna's default is medium, which costs more, and migration guides say temperature is only accepted with reasoning off.
  - Reranker: compare ms-marco-MiniLM-L6-v2 with gte-reranker-modernbert-base on dev questions, both pinned by commit and running in Docker.
- Done when prompt 0's finish line passes and `docs/models.md` has measured quality, seconds and cost per answer.

**0.2 Model layer (one worker, owns `models/`)**
- Build the service in Rust with the two adapters, OpenAI's batch mode, connection settings, retries, cost records and the $0.90 lifetime limit.
- Watch for: a rate-limit retry must respect the request's deadline. Never log request text or keys. Fail if an input is too long for the embedding model instead of cutting it. Token counts are estimates until the provider reports real usage, because the counting library doesn't know GPT-6 yet. Reserve each call's highest possible cost before sending it, so parallel calls can't pass the limit together. A retry counts as new spending.
- Every adapter passes the same test suite. Prove the design by running that suite against OpenAI and against a small local model in llama.cpp, changing only settings. The OpenAI run is a handful of short calls.
- Done when a search of the database, logs and traces finds no key, and a lint test shows that provider names can't appear outside `models/`.

**0.3 Fictional documents and questions (one worker, owns `fixtures/`)**
- Write a ledger of facts first: value, type, dates in force, access level. Then write documents that state them. Answer keys come from the ledger, and a test checks that every fact appears in its document.
- Render the 20 HR policies and 20 maintenance procedures to PDF from known text and tables. That also gives exact answers for the parsing metrics.
- Filings: three companies, three years each, printed to PDF, keeping the source URL and hash. Docling's docs don't promise page positions for HTML.
- HR sealed test: 600 answerable and 300 unanswerable questions. "Unanswerable" is the one critical group. Other sets are smaller and stay marked as drafts.
- Watch for: unanswerable questions must be near misses, not nonsense. Documents joined by a comparison question must stay in the same split.
- Done when the ledger, split and duplicate checks pass and I have read a random 50.

## Phase 1: Parallel cores (prompts 1, 2 and 4)

**1.1 Metrics (owns `evals/metrics/`)**
- Build the typed records, every stage metric in 4.1, the answer-key checker, and bootstrap intervals by session.
- `contracts/answer-format.md` defines the answer's first line and how code checks it.
- Watch for tied scores, no relevant documents, fewer than k results, and failed answers being dropped instead of scored 0.
- The answer-key checker is a judge too. Give it 60 hand-written tricky cases: units, number words, negation, two conflicting numbers.
- `ir_measures` has no ready-built package for Linux on ARM, so keep it in the Mac tests only.
- Done when results match `ir_measures` on 1,000 random rankings and prompt 1's property tests pass.

**1.2 Gate (two workers, own `evals/gate/` and `evals/gate_check/`)**
- Both work only from `docs/statistics.md` and don't see each other's code. Results must match to 9 decimal places.
- Method: a betting confidence sequence. It needed 16% to 51% fewer questions than the empirical-Bernstein version in my simulation.
  - D is the candidate's mean score minus live's for one session, from -1 to 1.
  - To test "the true mean is at most m", use Y = (D - m) / (1 + m).
  - Capital is the average, over 32 bet sizes f spaced evenly on a log scale from 0.004 to 0.95, of the product of (1 + f × Y).
  - Reject m once capital reaches 40. The lower end is the largest rejected m. The upper end is the same calculation on -D.
- Check values, before taking the best over earlier looks:
  - 60 wins, 20 losses, 120 ties: capital at m = 0 is 3211.23, interval +0.0548 to +0.3413.
  - 45 wins, 25 losses, 130 ties: capital at m = 0 is 4.4512, interval -0.0404 to +0.2392.
- Decision rules:
  - Each side has 2.5% error, so promotion uses exactly the 95% interval on screen. Rollback alarms use a stricter bound, shown beside it when it differs. `contracts/gate.md` has the exact rules.
  - Promote when every condition has been met and no alarm has fired. A condition once met stays met.
  - Rollback alarms share 5% equally: the primary metric, each critical group, and latency.
  - A critical group under 30 questions, unaccepted questions, or a hard check that hasn't run means hold, never pass.
- Judge-scored metrics: with judge difference F, human difference D and labelling chance p, use F, plus (D - F) / p when labelled. Divide this and the margin by (2 / p - 1).
- Watch for:
  - Feed results in the recorded shuffle order, not the order answers finish. Refusals finish first and would bias early looks.
  - Simulate identical releases with noisy answers. If every difference is zero, the test passes trivially.
  - Include a repeated t-test as a control that should fail. It wrongly promoted 22% to 38% in my run.
- Done when `pelorant validate-gate` reports both kinds of false promotion with simulation error, false rollbacks, and power at 1, 2, 5 and 10 points.

**1.3 Platform core (owns `platform/core/` and `platform/migrations/`)**
- Build the schema, row-level security, roles, config inheritance with origins, audit log, job queue, sign-in and short-lived tokens.
- Watch for:
  - Table owners bypass row security unless it is forced.
  - The tenant setting must be local to one transaction, or pooled connections leak it. A missing setting must return no rows.
  - Unique and foreign keys must include the organisation, or errors reveal another tenant's rows.
  - Platform admins reach content only through an unexpired grant, enforced by the database policy.
- Done when no ordered pair of tenants can read or write across the line. The test reads its table list from the database, so a new table without a policy fails.

**1.4 Gateway core (owns `gateway/`)**
- Build token checks, scope, storage clients, fusion, packing, the refusal check and deadlines, against a stub model layer.
- The Qdrant client is private, and its only public constructor needs a verified scope. Compile-fail tests prove it.
- The scoped client has no fetch by ID and accepts no caller filter. Qdrant's own tenant check let through both a fetch by ID and a two-organisation filter when I tested it.
- Watch for: read the release once per request, and ban `unwrap` and `expect` outside tests by lint.
- Done when a stopped reranker gives fused order marked "degraded" and no stage outlives the request deadline.

**1.5 Release report (three workers, one winner, owns `web/`)**
- Each builds the tokens, evidence plot and report independently from `docs/design.md`. I pick one and fold in the best of the others.
- Use React Aria Components for behaviour. All styling is ours, and lint bans raw hex values outside the token file.
- Watch for:
  - Archivo's default weight is 600, so `@font-face` must declare weights 100 to 900 and widths 62% to 125%.
  - Turn on tabular figures. Signs are wider than digits, so right-align with fixed decimals.
  - Code builds the verdict sentence from the decision record, never a model.
- Done when prompt 4's finish line passes in all seven states, in light, dark and high contrast, at four widths, by keyboard, and printed on A4 and Letter.

## Phase 2: One real path (prompts 1, 2 and 4)

**2.1 Ingestion, releases and deletion (owns `platform/ingest/` and `platform/releases/`)**
- Build parsing with Docling plus a plain-text parser for comparison, then chunking, embedding, indexing, manifests, promotion and deletion.
- Watch for:
  - Docling's character spans are per item, so compute document positions ourselves. Store page and box too.
  - Run the parser in a separate process with time and memory limits and remote fetching off.
  - Embed in batches, and store vectors by content hash, so unchanged text is never paid for twice.
  - Send plain text to Qdrant's built-in BM25 for documents and questions, so both are split into words the same way.
  - Unscoped Qdrant use in Python must fail lint, with a test that proves it.
  - Encrypt originals with a separate key for each organisation.
- Done when a killed job resumes without duplicates. Also, after deleting a document with a unique marker, no copy turns up in a database dump, Qdrant, stored files or logs. Backups and OpenAI's own logs are stated limits.

**2.2 Full query path (owns `gateway/`)**
- Build streaming, citations, the answer cache, traces, telemetry and the atomic release swap.
- Watch for:
  - Recheck access after retrieval, before generation and before the final event. Text already streamed can't be recalled; `SECURITY.md` says so.
  - Check citations in code: the source was in the prompt, and it contains the claim's numbers, dates and part numbers.
  - When the user disconnects, cancel the model call.
  - Telemetry carries IDs, timings and scores. Text goes only to the organisation's own store.
- Done when each domain gives one real cited answer and prompt 2's load, access-removal and degraded tests pass.

**2.3 Eval runs and judges (owns `evals/run/` and `evals/judge/`)**
- Build `pelorant eval`, `compare` and `gate`, resumable runs, judge calls with a fixed output format, and the report on real runs. Send questions in the recorded shuffle order, 100 at a time, and stop once the gate has decided.
- Watch for: a judge's quote must exist in the source. Pairwise judging runs both orders, and disagreement is a tie. A timeout counts as a wrong answer, but a provider outage or the spending cap makes the run incomplete. A judge from the answer model's family can be shown but never gates.
- Done when the report shows one real comparison and every number opens its run.

**2.4 Isolation and load tests (owns `tests/isolation/` and `tests/load/`)**
- Run every attack in 4.9 for every ordered pair of tenants, plus the two Qdrant gaps, forged tokens, hidden instructions in documents and data-stealing links.
- Measure gateway overhead with a stub model layer, sending requests at a fixed rate so a slow server can't hide its delay.
- Save each run with its attempt count. The gate's hard check reads that record.
- Done when there are zero observed leaks, attempts are reported, and swaps under load drop nothing and mix nothing.

## Phase 3: Why it failed, safe rollout, main screens (prompts 3, 5 and part of 7)

**3.1 Root-cause replay (owns `evals/replay/`)**
- Follow the order in 4.4 with the refusal check added.
- Watch for: five generations can come out identical, so vary the passage order and record it.
- Plant every fault in 4.7, plus parsing, citation, wrong-label and no-access cases, because 4.7 doesn't cover every cause. OpenAI embeddings have no prefixes, so replace "wrong embedding prefix" with questions embedded by the large model at the small model's size. Nothing errors, but results go wrong. The 100 questions per answer fault are a budget limit, so report the wider uncertainty.
- Done when the confusion matrix is published, misses included.

**3.2 Shadow and canary (owns `gateway/rollout/` and `platform/rollout/`)**
- Watch for: live and shadow share one rate limit and spending cap. Reserve capacity for live requests, and drop shadow work first.
- Done when a harmful candidate rolls back by itself on replayed traffic with recorded answers, with questions and time to detection recorded.

**3.3 App frame, Domains, Ask and Trace. 3.4 Failures, Documents, Evals and Settings (one worker each)**
- Each owns its own folders under `web/src/screens/`; 3.3 also owns the app frame. Read the release report code first and reuse it.
- Watch for:
  - Convert text positions before highlighting a passage.
  - On switching organisation, cancel requests, clear caches and remount. Test it with a slow response from the old organisation that arrives after the switch.
  - Nothing may shift while an answer streams.
- Done when every screen has all six states, works by keyboard, stays smooth at 10,000 rows, and I have looked at both themes at 1440 and 390.

## Phase 4: People, onboarding, live evals (prompts 6 and 7)

- **4.1 Review and Judges.** The server hides votes in two-person mode, not just the screen. Labels picked because the judge was unsure stay out of the random sample. Done when a full review session works without a mouse.
- **4.2 Releases, New domain, question generation and config search.** The server refuses config search on any set except dev. Done when a browser test takes a new organisation from empty to a published domain with no file changes.
- **4.3 Live evals.** Record each sampling chance and set a minimum, so no single question gets a huge weight. Done when every drift alert links to example questions and a next step.
- **4.4 Transfer, routing, conflicts and Isolation screens.** Test cross-organisation suppression with synthetic organisations. Done when every matrix cell opens its run.

## Phase 5: Adversarial review (prompt 8)

- Use seven fresh workers, one for each line of prompt 8. They get the spec and the code, not this plan.
- Every finding needs a failing test, and a different worker fixes it. I confirm the test fails before the fix and passes after.

## Phase 6: Benchmarks, demo, public repo (prompts 9 and 10)

- **6.1 Benchmarks.** SciFact has no dev split, so carve one from train. Its original licence is non-commercial, so the repo downloads it and never includes it. Compare BM25 with the published 0.665 on SciFact and 0.325 on NFCorpus.
- **6.2 Demo.** The story to try: release 12 is a modest baseline, 13 retrieves better but refuses too little, and 14 fixes what replay names.
- **6.3 Public repo.** Generate README tables from run files, with a test that fails on a typed-in number. Without an OpenAI key, the demo still opens and shows recorded runs, labelled as recorded. Test the start command from a clean clone, mark spec section 7 with evidence, then stop.

## How I review each package

1. Check out the branch fresh and rerun its checks. Pasted output doesn't count.
2. Read the whole diff for edits outside owned paths, weakened or skipped tests, stubs in place of real services, typed-in numbers and swallowed errors.
3. Break the code on purpose in at least three places and expect a test to fail each time. Examples: remove the organisation filter, swap live and candidate, drop failed answers, ignore deletions.
4. Compare with an independent reference where one exists: my gate simulation, `ir_measures`, the golden files.
5. Look at every screenshot myself.
6. Send it back with the failing evidence. After two failed rounds, I finish it myself.

## If we run short

Cut drift views first, then cross-organisation views, then conflict detection. Never cut gate validation, isolation tests, the adversarial review or an honest `STATUS.md`. Anything cut is listed as not built and gets no button.

## What I tested today

All of this ran in a scratch folder, outside the repo.

- **Qdrant 1.21.0:** scoring scoped to one organisation, domain and index didn't change when another organisation added 40 documents. Shared scoring did.
- **Gate method:** false promotions were 0.6% to 1.1% across five cases of 4,000 simulated runs each. A candidate that lost 25 points on the critical group was rolled back in 99% of 500 runs at 900 questions.
- **Colours and font:** contrast for every token, and Archivo's tabular figures at six widths and three weights.
- **Python packages:** the newest versions resolve together on 3.14 for this Mac and for Linux on ARM and Intel. The one exception is a test-only package with no build for Linux on ARM. Python 3.15 fails because Docling needs a package with no 3.15 build yet.
- **Web packages:** the newest versions install, type-check and build together with TypeScript 7.1.2. I ran this on Node 24.
- **Correction:** an earlier draft pinned Python 3.13 and TypeScript 5.9.3 for the whole app. Neither is needed.

## Sources

[Qdrant multitenancy](https://qdrant.tech/documentation/manage-data/multitenancy/index.md), [Qdrant BM25](https://qdrant.tech/documentation/inference/inference-bm25/index.md), [text-embeddings-inference](https://github.com/huggingface/text-embeddings-inference), [llama.cpp speeds on Apple chips](https://github.com/ggml-org/llama.cpp/discussions/4167), [SeaweedFS](https://github.com/seaweedfs/seaweedfs), [MinIO, archived](https://github.com/minio/minio), [Docling](https://docling-project.github.io/docling/), [betting confidence sequences](https://arxiv.org/abs/2010.09686), [prediction-powered e-values](https://arxiv.org/abs/2502.04294), [EnterpriseRAG-Bench](https://github.com/onyx-dot-app/EnterpriseRAG-Bench), [BEIR datasets](https://github.com/beir-cellar/beir/wiki/Datasets-available), [published BM25 scores](https://arxiv.org/abs/2306.07471), [SciFact licence](https://huggingface.co/datasets/allenai/scifact), [SEC access rules](https://www.sec.gov/os/accessing-edgar-data), [Archivo](https://github.com/Omnibus-Type/Archivo), [gpt-6-luna](https://developers.openai.com/api/docs/models/gpt-6-luna), [OpenAI pricing](https://developers.openai.com/api/docs/pricing), [OpenAI embeddings](https://developers.openai.com/api/docs/guides/embeddings), [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data), [luna settings](https://docs.litellm.ai/blog/gpt_6_sol_luna), [pg_textsearch](https://github.com/timescale/pg_textsearch), [vector store comparison](https://aimultiple.com/open-source-vector-databases)
