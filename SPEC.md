# Pelorant: product and engineering spec

Pelorant is a self-hosted RAG platform for many organisations and many knowledge domains. Its job is to prove, for each organisation and domain, that answers are good and that a change made them better.

The name is coined from *pelorus*, the ship's instrument a navigator uses to take bearings on known landmarks. On 27 December 2026 it was free on GitHub, crates.io, PyPI and npm. The official trademark registers have not been searched.

This file is the contract. If a prompt and this file disagree, this file wins. If something here is wrong or impossible, stop and say so. Do not quietly work around it.

## 1. Rules that always apply

1. **Never invent a number.** Every metric in the code, UI, README or demo comes from a recorded run. Missing results read "Not measured".
2. **The caller never chooses the tenant.** Organisation and domain access come from the verified token, on the server.
3. **"Inconclusive" is a real result.** Never round it up to a pass.
4. **Local by default, hosted models allowed.** Everything runs locally on open-source software, except models, which may be hosted. Every model call goes through the model layer (3.1), and a fully local setup must keep working. Total paid spend is capped at $0.90 for the whole project until the owner raises it. Record every licence in `LICENSES.md`.
5. **Check, don't recall.** Look up current docs before using a library's API. Pin exact versions in lockfiles.
6. **Reuse mature engines.** Do not write a vector database, tokenizer or model server.
7. **Finish vertically.** A thin feature that works end to end beats five stubs. No fake buttons and no TODO screens.
8. **Say what is unfinished.** Keep `STATUS.md` with three lists: works and tested, works but untested, not built.

## 2. Concepts

```
Platform
 └─ Organisation             isolation boundary
     └─ Domain               one knowledge base and one quality bar
         ├─ Documents        versioned sources with access lists
         ├─ Test sets        dev, sealed test, regression, adversarial
         └─ Releases         immutable; one live, at most one candidate
```

**Domain config** inherits platform, then organisation, then domain. The UI shows where each value came from.

**A release is a manifest** whose ID is the SHA-256 of its canonical JSON. It pins:

- document snapshot, parser, chunker, embedding model and revision
- index settings, fusion weights, reranker and revision
- prompt, generation provider, model and revision, decoding settings. Never a key or connection name
- where a provider offers no dated revision, the model name, marked "unpinned"
- refusal threshold and token budget

**An eval run** is a separate immutable record. It pins the release ID, test set version, judge version, metric code version, seed and hardware. A new judge therefore never changes a release ID. When either release uses an unpinned model, live and candidate always run side by side in the same eval run, and a small fixed question set runs first to detect a changed model.

**Deletion overrides immutability.** When a document is deleted for legal or access reasons:

- a tombstone blocks it at query time in every release at once
- a job purges its text, vectors, caches, traces and derived test questions. Backups and a hosted provider's own logs are out of its reach, and `SECURITY.md` says so
- affected releases and eval runs are marked "amended"; they are never silently rewritten

### Roles

| Role | Can do |
|---|---|
| Platform admin | Manage organisations, see health and aggregate metrics. No documents, questions or answers without a time-limited, audited grant from the organisation |
| Org admin | Everything inside their organisation |
| Domain owner | Documents, test sets, releases and promotion for their domains |
| Reviewer | Label answers and review draft questions |
| Member | Ask questions, limited by document access lists |

## 3. Architecture

| Part | Technology | Owns |
|---|---|---|
| `gateway/` | Rust, axum, tokio | Auth, tenant scope, query path, streaming, shadow and canary routing, deadlines |
| `platform/` | Python, FastAPI | Organisations, domains, releases, ingestion, labels, admin API |
| `evals/` | Python | Metrics, judges, statistics, root-cause replay, gate. A standalone library with a CLI |
| `web/` | React, TypeScript, Vite | The interface |
| Postgres | | Metadata, manifests, labels, audit log, job queue (`SKIP LOCKED`) |
| Qdrant | | Dense and sparse vectors |
| S3-compatible storage | | Originals, parsed text, eval artifacts |
| `models/` | Rust | The model layer. The only code that knows providers or holds keys |
| Models | OpenAI `gpt-6-luna` for answers, `text-embedding-3-small` for embedding, a small open reranker in TEI. llama.cpp and vLLM as optional local servers | Set by config, one job at a time |
| OpenTelemetry with OpenInference | | Traces, exportable to Phoenix or any OTel backend |

`docker compose up` starts everything. Local model servers are optional profiles; the GPU one is untested until run on such a machine. Do not add Kafka, Redis, Temporal or Kubernetes without a measured need.

### Query path

```
authenticate → resolve scope → pick release → apply access filter
 → dense + sparse retrieval (parallel) → tuned fusion → rerank
 → pack context → enough evidence? ─ no → refuse, show nearest sources
                                   └ yes → stream answer → check citations
```

- One deadline for the whole request, with a budget per stage. If the reranker times out, serve fused order and mark the trace "degraded".
- Live requests never wait for shadow work. Shadow uses a bounded queue, drops on overflow and counts the drops.
- Canary assignment is a stable hash of session and experiment, stored at the session's first request. Raising the canary share never moves a running conversation. After a rollback, its sessions move to live at their next question and leave the comparison.
- Cache keys include organisation, domain, release, access-list hash and tombstone version.
- Retrieved text is untrusted data. It is delimited in the prompt, has no tool access, and rendered output is sanitised.

### 3.1 Model layer

- Jobs are: answer, judge, embed, rerank, draft questions. Callers name a job, never a provider.
- A connection holds the provider, address, model, key name, model family, price, limits and supported features.
- It owns keys, retries, rate limits, deadlines, the spending limit and a cost record for every call.
- Each call's highest possible cost is reserved before sending. If the spending record can't be read, every paid call is refused.
- A new key changes nothing else. A new answer model is a new release. A new embedding model is a new release and a new index, built beside the old one.
- Each organisation can see which provider receives its text, and can restrict itself to local models.

### Isolation

- Postgres row-level security, using a role that cannot bypass it.
- One Qdrant collection per embedding model, with an indexed tenant field. Large tenants can move to their own shard.
- **Scope keyword (IDF) statistics to each tenant.** Shared statistics hurt relevance and can leak information about other tenants.
- One scoped client per request. Unscoped Qdrant calls must not compile in Rust or pass lint in Python.
- Object storage prefixes and encryption keys are separate for each organisation.

## 4. Eval system

This is the reason the product exists. Spend the most care here.

### 4.1 Micro: every stage has its own score

| Stage | Metrics |
|---|---|
| Parsing | Text coverage, table cell accuracy, reading order, on a labelled sample |
| Chunking | Share of evidence spans kept whole in one chunk, duplication |
| Retrieval | Recall@k, nDCG@10, MRR, with and without access filters |
| Fusion and reranking | nDCG change, evidence promoted into or pushed out of the context |
| Context | Evidence recall in the final prompt, share of tokens wasted |
| Answer | Correctness, completeness, support by the sources |
| Citations | Precision (does the source support the claim?) and recall (is each claim cited?) |
| Refusal | Wrong refusals, and wrong answers to unanswerable questions, reported separately |
| Speed and cost | p50, p95 and p99 per stage, time to first token, tokens, GPU seconds |

Test metric code against `ir_measures` or `pytrec_eval`, and against hand-worked examples.

### 4.2 Macro: is this domain good enough?

- Report each metric with a 95% interval and sample size. Bootstrap by question or session, never by claim.
- Break results down by question type, document type, language, length, difficulty and access level.
- Always show the worst slice beside the average. Slices under 30 questions say "too few to judge".
- Do not combine metrics into one magic score.

### 4.3 Cross-domain: what transfers?

- **Transfer matrix:** configurations tuned on each domain (rows), scored on every domain (columns).
- **Aggregates:** equal weight per domain plus the worst domain. Traffic-weighted is shown separately.
- **Routing:** questions sent to the wrong domain, questions needing two domains, and domains that contradict each other.
- **Privacy:** cross-organisation views contain aggregates only, and only for organisations that opted in. Figures covering fewer than five organisations are suppressed. The transfer matrix may name a domain only with its organisation's opt-in.

### 4.4 Root-cause replay

For each failed answer, change one thing at a time and record what fixes it. Stop at the first confirmed cause.

| Check | If true, the cause is |
|---|---|
| The label or judge is wrong on review | Bad label, or judge error |
| No source contains the answer | Missing content |
| The user is not allowed to see the source | Correct refusal, not a failure |
| The source has it but parsed text does not | Parsing |
| Parsed text has it but no chunk keeps it whole | Chunking |
| A chunk has it but it is not in the candidates | Retrieval |
| It is in the candidates but dropped by the reranker | Reranking |
| It was reranked but cut from the prompt | Context packing |
| The evidence was good enough but the system refused, or it was missing and the system answered | Refusal check: too strict, or too loose |
| It was in the prompt but the answer is wrong | Generation |
| The answer is right but the source is wrong | Citation |

Confirm by counterfactual: put the correct passages in the prompt and generate 5 times. Label the result "confirmed" if at least 4 pass, "unstable" for 2 or 3, and "not confirmed" otherwise. Unstable and unconfirmed cases keep every plausible cause. Never force one.

That rule fits causes before generation. When the correct passages were already in the prompt, generation is "confirmed" if at most 1 of 5 passes with only those passages. If 4 or more pass, the likely cause is a crowded context. Vary passage order between the five runs and record it.

### 4.5 Judges are tested too

- Prefer code over judges: exact numbers, dates, citation IDs and schemas are checked in code.
- Judges return a structured verdict with the quoted evidence. Verify that the quote exists in the source.
- Pairwise judging runs in both orders. If the orders disagree, record a tie.
- The judge is a different model family from the generator.
- Calibrate per domain and per metric on at least 150 **randomly sampled** human labels, some labelled by two people. Report sensitivity, specificity, agreement and human-to-human agreement.
- Correct judge-based scores with prediction-powered inference (PPI) and show the corrected interval.
- Past calibration can't protect a comparison, because a judge may favour one release's style. A judge-scored metric may gate only when people label a random share (default 20%) of that run's own question pairs and the gate tests the corrected difference. Metrics checked by code need no calibration.
- A judge from the answer model's family can be shown, but never gates.
- Until then, show the score as "uncalibrated" and do not let it promote a release.
- A new judge model, prompt or rubric needs new calibration.
- Labels chosen because the judge was unsure are useful, but keep them out of the random calibration sample unless you reweight them.

### 4.6 Test sets

- **Dev** for tuning, **sealed test** for release decisions, **regression** for past failures, **adversarial** for attacks. Split by source document so near-duplicates cannot cross.
- Every look at the sealed test is logged. Warn after 20 decisions and suggest a refresh.
- New domains start with generated questions covering lookup, multi-step, comparison, numeric, time-sensitive, conflicting-source, unanswerable and access-restricted cases.
- Generated questions are drafts until a person accepts them. Reports always show the share that is generated.

### 4.7 The release gate

Compare the candidate with live on the **same questions**, using paired differences.

- Results are checked repeatedly, so use **confidence sequences**, which stay valid under repeated looks (empirical-Bernstein or betting, for bounded values). Never use repeated ordinary t-tests.
- The unit is the session, not the message. Shuffle replay order with a recorded seed.
- The owner sets the mode, primary metric, margins and maximum sample **before** the run. They are locked once it starts.

| Mode | Promote when |
|---|---|
| Improve | The lower bound of the primary difference is above 0 |
| No worse | The lower bound is above minus the margin |

In both modes, promotion **also** needs every critical slice above minus its margin, all hard checks passing, and calibrated judges.

- **Roll back** a canary when the primary upper bound is below 0 (Improve mode) or minus the margin (No worse mode), when a critical slice's upper bound is below minus its margin, or when any hard check fails. Split the error rate across these alarms.
- **Hold** in every other case. At the maximum sample the result is "Inconclusive" and live stays live.
- **Hard checks:** zero cross-tenant leaks, zero access violations, no broken deletions, cost within budget. A check that hasn't run means hold.
- **Latency** is tested as the share of requests over budget, with the same method, as one of the split alarms.

**Prove the gate works** and publish the results:

1. Identical releases in Improve mode, 1,000 simulated runs: false promotions at or below 5%, allowing for simulation error.
2. A true effect sitting exactly on the margin in No worse mode: same limit.
3. Planted faults: broken chunker, wrong embedding prefix, reversed reranker, stale index, truncated context, a prompt that ignores sources, and one that harms only a single critical slice. Report detection rate and median questions to detection.
4. Power curves showing how many questions are needed to see a 1, 2, 5 and 10 point change.

### 4.8 Live evals

- Shadow: every sampled request also runs on the candidate. Users never see the result.
- Canary: 1%, 5%, 25%, 50%, 100%, each step passing the gate. Every sampled canary question also runs on the other release in shadow, so the gate always has matched pairs.
- Sampled judging within a daily budget. Record the sampling probability so estimates can be reweighted.
- Drift in questions, retrieval scores, refusals and unanswered topics. Drift opens an investigation; it does not decide quality by itself.
- User feedback is a signal, not truth. Clicks and thumbs are biased.
- Replayed or simulated traffic is always labelled as such.

### 4.9 Isolation and attack tests

- Plant unique marker documents in every tenant. Query from every other tenant by exact text, paraphrase, ID, filter tampering, cache timing, citations, traces, exports and error messages.
- Attack with instructions hidden in documents, poisoned documents, data-stealing links and requests to reveal the prompt.
- Test access removal and deletion **during** active queries.
- Zero observed leaks is a test result, not a proof of security. Say so, and show how many attempts were made.

### 4.10 Explain every answer

A person must be able to take any answer and find out exactly why the system gave it, without reading logs.

**From macro to micro, every number opens the level below it:** platform, organisation, domain, release, group of questions, question, stage, passage, claim. No number is a dead end. The last step is always the raw record.

For every answer, record and show:

- **What it used:** release, model and provider, prompt, settings, access groups in force, index and document versions
- **What each stage did:** input, output, time, cost, and what it dropped with the reason
- **Each passage's journey:** dense rank, keyword rank with the words that matched, fused rank, reranked rank, and whether it reached the prompt, was cut, was cited, or was blocked by access
- **Each decision:** the refusal score against its threshold, any timeout, fallback, cache hit or retry
- **Each claim:** the passage behind it and the result of every citation check
- **A plain "why" summary,** built by code from the record, never written by a model

Tools on any answer:

- **Compare** two answers to the same question, stage by stage, with the first difference marked
- **What if:** remove a passage, change the threshold, or swap the release, and see the result. Labelled as an experiment, never mixed into live metrics
- **Export** the full record as JSON

Rules:

- A record missing any stage is marked "incomplete trace". Trace completeness is itself a metric, with a target of 100%.
- Never claim to show the model's inner reasoning. Show what it was given, what it returned, and what changed the result when tested.
- Records follow the same access rules, tenant isolation and deletion as documents.

## 5. Interface

### 5.1 Idea

A pelorus is a ship's sighting instrument: a fixed scale for taking bearings on known landmarks. The interface should feel like one: calm, exact and quick to read.

**Colour belongs to evidence.** The interface itself is ink on cool silver. Buttons, navigation and selection use ink, not a brand colour. Blue always means the live release and gold always means the candidate, on every screen. Users should learn this in a minute.

**The one memorable element is the evidence plot** (5.6). Everything around it stays quiet.

### 5.2 Colour tokens

| Token | Light | Dark | Use |
|---|---|---|---|
| `canvas` | `#E9EDEE` | `#12181A` | Page |
| `surface` | `#FAFBFB` | `#1B2326` | Working area |
| `sunken` | `#DDE3E5` | `#263034` | Wells, selected rows. Never behind evidence marks: use an ink outline there |
| `ink` | `#162226` | `#E8EEEF` | Main text, primary buttons |
| `ink-2` | `#44555B` | `#B4C1C5` | Secondary text |
| `ink-3` | `#5A6A70` | `#93A2A7` | Captions. In light mode, never on `sunken` |
| `control` | `#7E8E94` | `#6F7F85` | Input borders on `surface` |
| `live` | `#2A66B8` | `#5B93DC` | Live release |
| `candidate` | `#B07A12` | `#C08A24` | Candidate release |
| `third` | `#8A3F7D` | `#B565A6` | A third series only, always with a dashed line or a direct label |
| `pass` | `#1E6B45` | `#6CC495` | Verdict text and icon |
| `hold` | `#8A5300` | `#E0A94A` | Verdict text and icon |
| `fail` | `#A62B2B` | `#F0857D` | Verdict text and icon |

- The text tokens reach 4.5:1 on `canvas` and `surface`. The series colours pass colour-blind checks on `surface`.
- Verdicts always have an icon and a word. Colour never carries meaning alone.
- `hold` is close to `candidate`. Never use `hold` as a chart mark or a bare dot.
- Organisations can add a logo and name. They cannot recolour evidence or verdicts.
- Themes: light, dark, system, plus high contrast.

### 5.3 Type

- **Archivo** (variable, open licence), self-hosted. Use its width axis: slightly narrow in dense tables, normal for reading, slightly wide for page titles. That one family gives the product its voice.
- Tabular figures wherever numbers align. Confirm the font build supports them; if not, choose another variable family with a width axis.
- A monospace face only for code, raw JSON and hashes. Never for labels.
- Scale: 12, 13, 14, 16, 20, 28, 40. Interface text 14/20. Reading text 16/26, at most 70 characters wide. Nothing below 12.
- Weights: 400, 500 and 650. Sentence case everywhere.

### 5.4 Space, shape, motion

- 4px base: 4, 8, 12, 16, 24, 32, 48, 64. Space inside a group is always smaller than space between groups.
- Table rows: 36px compact, 44px comfortable. Touch targets are at least 44px on touch screens.
- Structure comes from alignment, space and tone. Use a line only when those fail. Do not wrap content in cards by default.
- Radius: 2px for marks, 6px for controls, 10px for dialogs, 0 for page regions. Only things that float have a shadow.
- Motion answers an action: 120ms for state changes, 200ms for panels. No entrance animations. Respect reduced motion.
- One planned moment: when a gate decision lands, the intervals settle to their final position once and the verdict appears.

### 5.5 Layout and navigation

- Left rail, 224px, collapses to 56px: organisation and domain switcher on top, then Domains, Ask, Answers, Documents, Releases, Evals, Failures, Analytics, Review, Settings.
- The current organisation and domain are always visible. Switching clears the previous tenant's data from memory **before** the next screen paints.
- Command menu on Cmd/Ctrl+K. Every list works by keyboard.
- Filters, tabs and selections live in the URL, so any view can be shared.
- Side panels for inspection, full pages for work, dialogs only for irreversible actions.
- Design at 1440, then check 1920, 1024 and 390. On phones, Ask, approvals and reports work fully. Dense tables become ranked lists.

### 5.6 Signature screen: release report

The first screen to build and the one in the README.

```
Benefits policy                          [Export]  [Promote v13]
Release 13 against release 12

Ready to promote
Answers improved. No critical group got worse.

                       worse  |  better          change   questions
All questions                 |  ├──●──┤          …          …
Lookup                      ├─|─●──┤              …          …
Multi-step                    | ├───●────┤        …          …
Unanswerable              ├──●|──┤                …          …  Critical
                     margin ┊ 0

What changed          Hard checks            Cost and speed
Failures fixed / introduced            How this was measured
```

The numbers are left out on purpose. Real runs fill them.

- One row per slice. A thin line for the interval, an 8px dot for the estimate, a zero line and a dashed margin line. All rows share one scale.
- Worst result first by default. Critical slices are pinned and labelled.
- Hover or focus gives exact values. Click opens the questions behind the row. A table view is one key away.
- The verdict is a sentence, not a badge. It says why, and what would change it.
- "How this was measured" shows test set, share generated, judge calibration, sealed-test looks, seed and hardware.
- "Inconclusive" gets the same visual care as success, and says roughly how many more questions are needed.
- It prints cleanly on A4 and Letter.

### 5.7 Other screens

| Screen | The question it answers | Main element |
|---|---|---|
| Domains | Where do I need to act today? | A list ordered by need, with one plain reason for each |
| Ask | Can I trust this answer? | Answer left, sources right. Selecting a claim highlights its exact passage |
| Trace | Exactly why did it answer this? | The "why" summary first. Then stages along the top with time and cost. Below, how each passage moved in rank from retrieval to prompt. Claims link both ways to passages |
| Answers | Which answers should I look at? | Every answer, searchable and filterable by result, cause, release, cost and speed. Each opens its trace |
| Analytics | What is changing, and where? | One question at a time: quality, speed, cost, refusals or usage, over time and by group. Every point opens the answers behind it |
| Evals | What was measured, and when? | Every run with its state, purpose and result |
| Settings | Who can do what, and which values apply? | Members and roles, inherited config with its source, model connections, spending |
| Failures | What should I fix first? | Failures grouped by confirmed cause, ordered by how many questions a fix could recover |
| Transfer | What works across domains? | The matrix, diverging around grey, with values in every cell |
| Review | Is this answer right? | One item at a time with evidence beside it. Keys 1 to 4, undo, two-person mode with hidden votes |
| Judges | Can I trust the scores? | Agreement with people per metric, and what is still uncalibrated |
| Documents | Is my content usable? | Original page beside parsed text, with problems marked |
| Releases | What is live, and since when? | A timeline with a manifest diff between any two releases |
| Isolation | Are clients separate? | Attempts by attack type and pair of tenants, with the last run time |
| New domain | How do I get started? | Upload, check parsing, review questions, compare configurations, publish |

### 5.8 Writing

- Name things in the user's words: "Questions", not "eval samples". Show technical terms in a detail view.
- Buttons say what happens, and the confirmation matches: "Promote v13", then "v13 promoted".
- Errors say what happened and what to do next. No apologies and no jokes.
- Empty screens explain the first step and offer it.
- Every async screen has loading, empty, partial, error, no-permission and stale states.

### 5.9 Not allowed

- Purple or blue gradients, glass effects, glows, blobs, sparkle icons, emoji, robot imagery
- A row of big-number tiles as the default dashboard
- Grids of identical rounded cards with the same shadow
- All-caps labels above headings, strings joined by middle dots, arrows added to button text
- Charts with two y-axes, pie charts, gauges, 3D, rainbow scales
- Unstyled component-library defaults
- Hype words such as "seamless", "unlock", "supercharge", "AI-powered"
- Placeholder names, fake testimonials, made-up metrics

- Decorative charts. Every chart answers a question written as its title
- More than one accent of attention per screen

### 5.10 Quality floor

- A screen is finished only after its images are compared side by side with the release report, in both themes, and its weakest points fixed. The reviewer names the one question the screen answers and checks that it is the clearest thing on it

- WCAG 2.2 AA, full keyboard use, visible focus, screen-reader summary for each chart
- Largest contentful paint under 1.5s on the local production build, interactions under 100ms, tables of 10,000 rows stay smooth
- No layout shift while answers stream
- Accessible behaviour from an unstyled library such as Radix or React Aria. All visual styling is ours

## 6. Demo

Two fictional organisations and three domains. Fictional documents are clearly labelled.

| Organisation | Domain | Why it is hard |
|---|---|---|
| Halden Rail | HR policy | Versions, exceptions, access levels |
| Halden Rail | Signal maintenance | Tables, part numbers, exact procedures |
| Orrin Vale Research | Public company filings | Numbers, dates, comparing years |

The demo story: a candidate release improves the average but harms one critical group. The gate blocks it, root-cause replay names the stage, the fix ships as a new release, and that one passes. **Run this for real and accept whatever happens.** If it comes out differently, show the real result.

For credible external numbers, run BEIR subsets for retrieval, then Onyx's EnterpriseRAG-Bench for end-to-end answers when the budget allows. Until then it reads "Not measured". Follow each benchmark's rules and check each licence.

## 7. Done means

- [ ] A clean clone reaches a working demo with one documented command
- [ ] A new domain can be added with no code change
- [ ] Any answer can be traced from a dashboard number to the exact passage and decision behind it, and trace completeness is reported
- [ ] The answer model can be switched to a local one by settings alone
- [ ] Isolation suite passes with zero observed leaks, and attempts are reported
- [ ] Gate validation (4.7) is reproducible and published
- [ ] Swap and rollback under load drop no requests and mix no releases
- [ ] Every number in the README links to a run
- [ ] Main screens pass accessibility checks in all themes at all four widths
- [ ] `STATUS.md` is honest
