Pelorant: build prompts
How to use these
Create an empty repo and put SPEC.md in its root.
Before the Fable window, run prompt 0 with another model. It handles setup, downloads and containers.
During the window, run prompts 1 to 4 with Fable. They hold the difficult reasoning and the design.
Afterwards, run prompts 5 to 10 with another strong model.
Commit after each prompt. If Fable time runs short, finish the current prompt and move the rest to the other model.

Paste one prompt at a time. Each one ends with checks, so a failure stays small.

Prompt 0: Setup (before the window)
Read SPEC.md fully. Set up the repo so later work starts immediately.
Do not build product features.

Do:
1. Create gateway/ (Rust), platform/ (Python), evals/ (Python library
   and CLI), web/ (React, TypeScript, Vite), infra/, fixtures/, docs/.
2. Check current stable versions in official docs. Pin them.
3. Docker Compose: Postgres, Qdrant, S3-compatible storage, embedding
   and reranking server, generation server. CPU and GPU profiles, with
   health checks.
4. Pick open-weight models that fit this machine. Confirm each loads in
   its server and returns a sane result. Record name, revision, licence
   and memory use in docs/models.md. The judge must be a different model
   family from the generator.
5. Download the BEIR SciFact and NFCorpus datasets. Verify checksums and
   record licences.
6. Write the fictional Halden Rail documents from SPEC section 6: about
   20 HR policies and 20 maintenance procedures, with realistic versions,
   exceptions, tables and access levels. Mark each one as fictional.
   Fetch a small set of public company filings from an official source.
7. A task runner with: dev, test, lint, demo, eval, reset.
8. CI for lint, types and unit tests.
9. CLAUDE.md with the commands and the rules from SPEC section 1.
10. STATUS.md with the three lists from the spec.

Finish when `dev` starts every service healthy, `test` passes, and one
real embedding, one rerank and one generation have succeeded. Show me the
output and list anything you could not get working.
Prompt 1: Eval engine and release gate (Fable)
Read SPEC.md sections 1, 2 and 4. Build the evals/ library: metrics,
statistics and the release gate. This is the core of the product, so
correctness matters more than breadth.

Before coding, write docs/statistics.md, one page at most:
- the confidence sequence you chose, its assumptions and its source
- the unit of analysis and how dependence within a session is handled
- why requiring every condition to promote needs no correction for false
  promotion, while several rollback alarms do
- where the guarantee stops: drift, reused test sets, biased judges
If you find an error in the spec's statistics, tell me and propose a fix.

Then build:
1. Typed, immutable records for questions, answers, evidence, eval runs
   and verdicts.
2. Retrieval, citation and refusal metrics, tested against a reference
   library and hand-worked cases. Include ties, no relevant documents,
   and fewer than k results.
3. Paired bootstrap intervals, clustered by session.
4. The confidence sequence and the gate, in both modes, with critical
   slices, hard checks, a locked configuration and a maximum sample.
   Every decision returns machine-readable reasons.
5. Judge calibration with sensitivity, specificity, agreement and
   prediction-powered correction. Uncalibrated judges cannot promote.
6. The validation suite: identical releases, true effect on the margin,
   planted effects including one harmful slice, and power curves. Use
   fixed seeds and vectorise it. Write JSON results and a short report.
7. CLI: pelorant eval, pelorant compare, pelorant gate, pelorant validate-gate.

Property tests must cover: swapping live and candidate flips the sign,
shuffling documents with equal labels does not change metrics, and more
data never unlocks a changed configuration.

Finish by running everything and reporting the measured false-promotion
rate with its simulation error. If it is above 5%, find the cause. Do not
loosen the test.
Prompt 2: Releases, isolation and query gateway (Fable)
Read SPEC.md sections 2, 3 and 4.9. Build the vertical path from an
uploaded document to a cited answer, for two organisations and three
domains.

Python platform:
- Postgres schema with row-level security and a non-bypass role
- inherited configuration that reports where each value came from
- ingestion: parse, chunk, embed, index. Resumable and idempotent, with
  exact source offsets for every chunk
- release manifests with canonical hashing
- deletion with immediate tombstones and a purge job

Rust gateway:
- scope comes only from the verified token. Make an unscoped search
  impossible to express: the Qdrant client is private, and the only
  public constructor needs a verified scope
- the full query path in the spec, with one deadline and stage budgets
- atomic release swap; each request holds one release from start to end
- stable canary assignment by session, and shadow through a bounded queue
- streaming answers with structured citations
- OpenTelemetry spans using OpenInference names. Content is recorded only
  in the organisation's own store
- no unwrap outside tests

Tests:
- every isolation attack in 4.9 that applies so far, for every ordered
  pair of tenants
- swap and roll back repeatedly under concurrent load: no dropped
  requests and no mixed releases
- remove access and delete documents during active queries
- stop the reranker: answers continue and are marked degraded
- block shadow workers: live latency stays within noise

Finish with one real cited answer per domain, the isolation attempt
count, and gateway overhead at p50, p95 and p99 without model time. State
the hardware, concurrency and sample size.
Prompt 3: Root-cause replay (Fable)
Read SPEC.md section 4.4. Build root-cause replay in evals/ on top of
real traces from the gateway.

- Implement the checks in order. Match evidence by source offsets first,
  then normalised text. Never rely on exact string match alone.
- Confirm causes by supplying the correct passages and generating 5
  times. Use the spec's confirmed, unstable and not confirmed rules.
- Keep every plausible cause when the evidence is weak.
- A correct refusal due to access limits is a pass.
- Return a structured diagnosis: cause, confidence, evidence, the stage
  inputs and outputs, and a suggested fix.
- Group diagnoses by cause and estimate how many questions a fix could
  recover. Call it an estimate.
- CLI: pelorant why <answer-id> and pelorant why --run <run-id>.

Test it by planting each fault in 4.7 and checking that the diagnosis
names the right stage. Report a confusion matrix of planted against
diagnosed causes, including the ones it gets wrong.
Prompt 4: Design system and release report (Fable)
Read SPEC.md section 5 in full. You are the lead designer and the front
end engineer. Build the design system and one finished screen: the
release report in 5.6. Match the quality of a well-made professional
instrument, not a dashboard template.

First, write docs/design.md, one page at most:
- how colour, type, space and alignment express "colour belongs to
  evidence"
- the grid for the report at 1440 and at 390, as ASCII sketches
- three places where a generic dashboard would look different, and what
  you do instead
Revise anything that could belong to any other product.

Then build:
1. Tokens as CSS variables for light, dark and high contrast. No raw hex
   values in components.
2. Self-hosted Archivo with a width axis. Verify tabular figures.
3. Only the primitives this screen needs: button, table, tooltip, side
   panel, dialog, tabs, verdict, command menu. Accessible behaviour from
   an unstyled library, all styling ours.
4. The evidence plot as a reusable SVG component: shared scale, interval,
   estimate, zero and margin lines, pinned critical rows, hover and
   keyboard focus, click through to questions, table view, screen-reader
   summary, print styles.
5. The full report on data from real eval runs, in these states: ready,
   blocked, rolled back, inconclusive, running, not calibrated, error.
   States without a real run use a fixture, and the page visibly says
   "Fixture data".

Then review your own work:
- use Playwright to capture light and dark at 1920, 1440, 1024 and 390
- look at every image. Check alignment, rhythm, hierarchy, overflow,
  contrast, long names, and empty and extreme values
- list the five weakest things, fix them, and capture again
- repeat once, then remove one element that is not earning its place
- check the result against the "not allowed" list in 5.9

Finish with the final screenshots, accessibility results and anything you
are still not satisfied with.
Prompt 5: Main product screens
Read SPEC.md section 5 and docs/design.md. Study the release report code
first: it sets the standard. Reuse its tokens and components. Extend the
system only when a screen needs it, and record why.

Build in this order, finishing each before starting the next:
1. App frame, organisation and domain switcher, command menu
2. Domains
3. Ask, with streaming and claim-to-passage highlighting
4. Trace, showing how passages move in rank between stages
5. Failures, grouped by diagnosed cause
6. Documents, original beside parsed text

Every screen uses the real API and has loading, empty, partial, error,
no-permission and stale states. Filters and selections live in the URL.
Switching organisation clears cached data before the next screen paints;
write a test that proves it.

After each screen, capture both themes at 1440 and 390, look at them, and
fix what is weak before moving on.
Prompt 6: Review, judges, releases and onboarding
Read SPEC.md sections 4.5, 4.6, 5.7 and 5.8. Build:

1. Review: one item at a time, evidence beside it, keys 1 to 4, undo,
   two-person mode with hidden votes, and a separate random calibration
   queue. It must be usable for an hour without a mouse.
2. Judges: agreement with people per metric and domain, what is still
   uncalibrated, and how many labels remain.
3. Releases: timeline, manifest diff, promote, roll back, audit history.
4. New domain: upload, check parsing, review draft questions, compare
   configurations, publish. It can be left and resumed at any step.
5. Question generation covering every type in 4.6. Remove duplicates and
   check that each answer is supported by its source.
6. Configuration search on the dev set only. Show quality, latency and
   cost together and let the owner choose. Never touch the sealed test.

End-to-end test: a new organisation goes from empty to a published domain
through the interface, with no code or config file changes.
Prompt 7: Live evals and cross-domain
Read SPEC.md sections 4.3, 4.7 and 4.8. Build:

1. Canary steps with automatic promotion and rollback through the gate.
   A person can require approval before any step.
2. Sampled online judging with a daily budget and recorded sampling
   probabilities. Reweight the estimates.
3. Drift views for questions, retrieval scores, refusals and unanswered
   topics. Each alert links to example questions and a next step.
4. The transfer matrix, equal-weight and worst-domain results, routing
   errors, and conflicts between domains.
5. Cross-organisation views with opted-in aggregates only. Suppress
   groups too small to stay anonymous. Add tests.
6. A traffic replayer. The interface always labels its traffic as
   replayed.

Prove it: start a harmful candidate as a canary and show automatic
rollback, with the number of questions and elapsed time until detection.
Prompt 8: Adversarial review

Run this in a fresh session that has not seen the build.

You did not write this code. Read SPEC.md, then try to prove the project
wrong. Do not trust README.md or STATUS.md.

1. Isolation: get one tenant's data from another through the API, cache,
   traces, citations, exports, errors, timing or a changed token.
2. Statistics: check the confidence sequence against its source. Look for
   peeking, leakage between splits, wrong units, dropped failures and
   judge scores used without calibration.
3. Metrics: recompute five published numbers from raw data.
4. Concurrency: race swaps, deletions, access removal and cancellation.
5. Documents: hide instructions in uploads and try to change answers or
   send data out.
6. Interface: complete each main task by keyboard only, then at 390px,
   then with very long names and no data.
7. Honesty: find any claim in the docs or interface that is not backed by
   a recorded run.

Report each finding with severity, reproduction steps and a failing test.
Fix critical and high findings and run everything again. List what you
could not test.
Prompt 9: Benchmarks
Read SPEC.md sections 4 and 6. Produce results a sceptical reader can
reproduce.

1. Retrieval on SciFact and NFCorpus: BM25, dense, default RRF, tuned
   fusion, tuned fusion with reranking. Tune on train or dev only. If a
   dataset has no such split, carve one out and say so.
2. Report nDCG@10, Recall@100, paired intervals against the previous row,
   p50, p95 and p99 latency, and peak memory.
3. Compare BM25 with published values. Explain any gap.
4. Load test the gateway with an open-loop generator, so a slow server
   cannot hide its own delay. Report throughput at a fixed latency target.
5. If the hardware allows, run Onyx's EnterpriseRAG-Bench by its own
   rules. Otherwise mark it "Not measured".
6. Save raw outputs, seeds, versions and hardware. Generate every table
   from those files with one command.

Keep results that make us look bad. Do not claim "state of the art".
Prompt 10: Demo and public repo
Read SPEC.md sections 6 and 7. Prepare the public release.

1. Run the demo story for real. If the outcome differs from the script,
   change the story, not the data.
2. README, in this order: one sentence on what it does, the release
   report image, a one-command start, the demo story in five steps,
   measured results with links to runs, how the gate works with its
   validation results, architecture, limitations. No badge wall, no emoji
   and no hype.
3. docs/decisions/: short records for why Rust only in the gateway, why
   not a custom vector database, why confidence sequences, and why judges
   need calibration. Include what each choice costs.
4. A 90-second demo script and clean screenshots in both themes.
5. LICENSES.md, SECURITY.md, CONTRIBUTING.md and a licence for the repo.
   Ask me which licence I want.
6. Test the quick start from a clean clone.
7. Go through SPEC section 7 and mark each item with evidence. Leave
   unfinished items unchecked.

Do not publish or push anything. Show me the final state first.
Fix-up prompts

When a screen looks generic

Capture this screen in both themes at 1440 and 390 and look at it.
Compare it with the release report and SPEC section 5. Name the one
question this screen answers, and make that the clearest thing on it.
Remove anything that does not help answer it. Fix alignment and spacing
before touching colour. Show before and after images.

When the model says it is finished

Show evidence. For each requirement in this prompt, give the test or
command that proves it and its output. Mark anything without evidence as
not done, then finish it.

When the session is running out

Stop adding features. Get the build passing, commit, and update STATUS.md
with what works, what is untested, what is missing, and the exact next
step for someone with no context.
